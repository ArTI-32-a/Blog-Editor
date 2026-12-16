"""Run a trusted Windows GUI test on a separate, never activated Win32 desktop.

    python tests/isolated_gui.py --probe
    python tests/isolated_gui.py --timeout 90 -- python src/app.py --gui-self-test

The desktop separates windows and input queues. Files, the clipboard, IPC and
the user account are still shared. Never run system-wide input automation here.
"""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
from contextlib import ExitStack
import msvcrt
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid


class StartupInfo(ct.Structure):
    _fields_ = [
        ('cb', wt.DWORD), ('lpReserved', wt.LPWSTR), ('lpDesktop', wt.LPWSTR),
        ('lpTitle', wt.LPWSTR),
        *((key, wt.DWORD) for key in ('x', 'y', 'cx', 'cy', 'cols', 'rows', 'fill', 'flags')),
        ('show', wt.WORD), ('reserved', wt.WORD), ('data', wt.LPVOID),
        ('stdin', wt.HANDLE), ('stdout', wt.HANDLE), ('stderr', wt.HANDLE),
    ]


class ProcessInfo(ct.Structure):
    _fields_ = [('process', wt.HANDLE), ('thread', wt.HANDLE),
                ('pid', wt.DWORD), ('tid', wt.DWORD)]


class BasicLimits(ct.Structure):
    _fields_ = [
        ('processTime', ct.c_int64), ('jobTime', ct.c_int64), ('flags', wt.DWORD),
        ('minWS', ct.c_size_t), ('maxWS', ct.c_size_t), ('active', wt.DWORD),
        ('affinity', ct.c_size_t), ('priority', wt.DWORD), ('scheduling', wt.DWORD),
    ]


class JobLimits(ct.Structure):
    _fields_ = [('basic', BasicLimits), ('counters', ct.c_uint64 * 6),
                ('memory', ct.c_size_t * 4)]


def checked(result, function, args):
    if not result:
        raise ct.WinError(ct.get_last_error())
    return result


def bind(dll, name, result, *args, check=True):
    func = getattr(dll, name)
    func.argtypes, func.restype = args, result
    if check:
        func.errcheck = checked
    return func


ui = ct.WinDLL('user32', use_last_error=True)
kernel = ct.WinDLL('kernel32', use_last_error=True)
H, D, B, P, W = wt.HANDLE, wt.DWORD, wt.BOOL, wt.LPVOID, wt.LPWSTR
create_desktop = bind(ui, 'CreateDesktopW', H, W, W, P, D, D, P)
close_desktop = bind(ui, 'CloseDesktop', B, H)
open_input = bind(ui, 'OpenInputDesktop', H, D, B, D)
thread_desktop = bind(ui, 'GetThreadDesktop', H, D)
object_info = bind(ui, 'GetUserObjectInformationW', B, H, ct.c_int, P, D, P)
current_thread = bind(kernel, 'GetCurrentThreadId', D)
create_job = bind(kernel, 'CreateJobObjectW', H, P, W)
set_job = bind(kernel, 'SetInformationJobObject', B, H, ct.c_int, P, D)
assign_job = bind(kernel, 'AssignProcessToJobObject', B, H, H)
close = bind(kernel, 'CloseHandle', B, H)
start = bind(kernel, 'CreateProcessW', B, W, W, P, P, B, D, P, W,
             ct.POINTER(StartupInfo), ct.POINTER(ProcessInfo))
terminate = bind(kernel, 'TerminateProcess', B, H, D)
resume = bind(kernel, 'ResumeThread', D, H, check=False)
wait = bind(kernel, 'WaitForSingleObject', D, H, D, check=False)
get_exit_code = bind(kernel, 'GetExitCodeProcess', B, H, ct.POINTER(D))


def desktop_name(handle):
    buf = ct.create_unicode_buffer(512)
    size = D()
    object_info(handle, 2, buf, ct.sizeof(buf), ct.byref(size))  # UOI_NAME
    return buf.value


def check_desktop(expected):
    actual = desktop_name(thread_desktop(current_thread()))
    active = open_input(0, False, 0x0001)  # DESKTOP_READOBJECTS
    try:
        if actual != expected or actual.casefold() == desktop_name(active).casefold():
            raise RuntimeError('Desktop isolation check failed')
    finally:
        close_desktop(active)
    print(f'Hidden desktop verified: {actual}', flush=True)


def launch(desktop, argv, seconds):
    exe = shutil.which(argv[0])
    if not exe or Path(exe).suffix.lower() != '.exe':
        raise ValueError('Specify an executable, e.g. python or the path to the test .exe')
    cmd = ct.create_unicode_buffer(subprocess.list2cmdline([exe, *argv[1:]]))
    with ExitStack() as context:
        job = create_job(None, None)
        context.callback(close, job)
        limits = JobLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        set_job(job, 9, ct.byref(limits), ct.sizeof(limits))
        si = StartupInfo(cb=ct.sizeof(StartupInfo), lpDesktop=desktop, flags=0x100)
        pi = ProcessInfo()
        with ExitStack() as fds:
            null = fds.enter_context(open(os.devnull, 'rb'))
            for name, file in [('stdin', null), ('stdout', sys.stdout), ('stderr', sys.stderr)]:
                fd = os.dup(file.fileno())
                fds.callback(os.close, fd)
                os.set_inheritable(fd, True)
                setattr(si, name, msvcrt.get_osfhandle(fd))
            flags = subprocess.CREATE_NO_WINDOW | 0x00000004  # CREATE_SUSPENDED
            start(exe, cmd, None, None, True, flags, None, None, ct.byref(si), ct.byref(pi))
        context.callback(close, pi.process)
        context.callback(close, pi.thread)
        try:
            assign_job(job, pi.process)
        except BaseException:
            terminate(pi.process, 125)
            raise
        if resume(pi.thread) == 0xffffffff:
            raise ct.WinError(ct.get_last_error())
        status = wait(pi.process, seconds * 1000)
        if status == 258:
            print(f'Isolated test timed out after {seconds}s', file=sys.stderr)
            return 124
        if status != 0:
            raise ct.WinError(ct.get_last_error())
        code = D()
        get_exit_code(pi.process, ct.byref(code))
        return code.value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=90)
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command[:1] == ['--']:
        args.command.pop(0)
    if not 1 <= args.timeout <= 86400 or args.probe == bool(args.command):
        parser.error('Use --probe or specify a command. Timeout must be 1–86400 seconds.')
    name = f'ArTITest_{uuid.uuid4().hex}'
    # This handle has no DESKTOP_SWITCHDESKTOP right. The desktop is not inherited.
    desktop = create_desktop(name, None, None, 0, 0x00cf, None)
    try:
        if desktop_name(desktop) != name:
            raise RuntimeError('Unexpected desktop name')
        probe = [sys.executable, '-I', str(Path(__file__).resolve()), '--check', name]
        result = launch(name, probe, 10)
        if result or args.probe:
            return result
        return launch(name, args.command, args.timeout)
    finally:
        close_desktop(desktop)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--check':
        check_desktop(sys.argv[2])
    else:
        raise SystemExit(main())
