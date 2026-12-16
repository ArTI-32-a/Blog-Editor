"""Windows single-instance activation using public virtual desktop APIs."""
import ctypes as c
from ctypes import wintypes as w
import os
import time
import uuid

user = c.WinDLL('user32', use_last_error=True)
kernel = c.WinDLL('kernel32', use_last_error=True)
ole = c.WinDLL('ole32')
LRESULT, WPARAM, LPARAM = c.c_ssize_t, c.c_size_t, c.c_ssize_t
WNDPROC = c.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, WPARAM, LPARAM)


def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, args
    return fn


class WNDCLASS(c.Structure):
    _fields_ = [('style', w.UINT), ('proc', WNDPROC), ('extra', c.c_int), ('window_extra', c.c_int),
                ('instance', w.HINSTANCE), ('icon', w.HANDLE), ('cursor', w.HANDLE),
                ('background', w.HANDLE), ('menu', w.LPCWSTR), ('name', w.LPCWSTR)]


create_mutex = api(kernel, 'CreateMutexW', w.HANDLE, c.c_void_p, w.BOOL, w.LPCWSTR)
close_handle = api(kernel, 'CloseHandle', w.BOOL, w.HANDLE)
create_event = api(kernel, 'CreateEventW', w.HANDLE, c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR)
open_event = api(kernel, 'OpenEventW', w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
set_event = api(kernel, 'SetEvent', w.BOOL, w.HANDLE)
wait_event = api(kernel, 'WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)
set_prop = api(user, 'SetPropW', w.BOOL, w.HWND, w.LPCWSTR, w.HANDLE)
get_prop = api(user, 'GetPropW', w.HANDLE, w.HWND, w.LPCWSTR)
module_handle = api(kernel, 'GetModuleHandleW', w.HMODULE, w.LPCWSTR)
register_class = api(user, 'RegisterClassW', w.ATOM, c.POINTER(WNDCLASS))
unregister_class = api(user, 'UnregisterClassW', w.BOOL, w.LPCWSTR, w.HINSTANCE)
create_window = api(user, 'CreateWindowExW', w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                    c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p)
destroy_window = api(user, 'DestroyWindow', w.BOOL, w.HWND)
default_proc = api(user, 'DefWindowProcW', LRESULT, w.HWND, w.UINT, WPARAM, LPARAM)
find_window = api(user, 'FindWindowW', w.HWND, w.LPCWSTR, w.LPCWSTR)
register_message = api(user, 'RegisterWindowMessageW', w.UINT, w.LPCWSTR)
send_message = api(user, 'SendMessageTimeoutW', LRESULT, w.HWND, w.UINT, WPARAM, LPARAM, w.UINT, w.UINT, c.POINTER(c.c_size_t))
window_pid = api(user, 'GetWindowThreadProcessId', w.DWORD, w.HWND, c.POINTER(w.DWORD))
allow_foreground = api(user, 'AllowSetForegroundWindow', w.BOOL, w.DWORD)
show_window = api(user, 'ShowWindow', w.BOOL, w.HWND, c.c_int)
is_iconic = api(user, 'IsIconic', w.BOOL, w.HWND)
is_visible = api(user, 'IsWindowVisible', w.BOOL, w.HWND)
foreground = api(user, 'SetForegroundWindow', w.BOOL, w.HWND)
get_ancestor = api(user, 'GetAncestor', w.HWND, w.HWND, w.UINT)
last_popup = api(user, 'GetLastActivePopup', w.HWND, w.HWND)
ENUMPROC = c.WINFUNCTYPE(w.BOOL, w.HWND, LPARAM)
enum_windows = api(user, 'EnumWindows', w.BOOL, ENUMPROC, LPARAM)
get_foreground = api(user, 'GetForegroundWindow', w.HWND)
message_box = api(user, 'MessageBoxW', c.c_int, w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT)


class GUID(c.Structure):
    _fields_ = [('data', c.c_ubyte * 16)]

    @classmethod
    def parse(cls, text):
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class COPYDATA(c.Structure):
    _fields_ = [('tag', c.c_size_t), ('size', w.DWORD), ('data', c.c_void_p)]


class DesktopManager:
    def __init__(self):
        self.pointer = c.c_void_p()
        self.initialized = False
        init = api(ole, 'CoInitializeEx', c.c_long, c.c_void_p, w.DWORD)(None, 2)
        self.initialized = init >= 0
        cls = GUID.parse('AA509086-5CA9-4C25-8F95-589D3C07B48A')
        iid = GUID.parse('A5CD92FF-29BE-454C-8D04-D82879FB3F1B')
        create = api(ole, 'CoCreateInstance', c.c_long, c.POINTER(GUID), c.c_void_p, w.DWORD, c.POINTER(GUID), c.POINTER(c.c_void_p))
        try:
            self.check(create(c.byref(cls), None, 1, c.byref(iid), c.byref(self.pointer)))
        except Exception:
            self.close()
            raise

    @staticmethod
    def check(result):
        if result < 0:
            raise OSError(f'Windows 虚拟桌面操作失败：0x{result & 0xffffffff:08X}')

    def method(self, index, result, *args):
        table = c.cast(self.pointer, c.POINTER(c.POINTER(c.c_void_p))).contents
        return c.WINFUNCTYPE(result, c.c_void_p, *args)(table[index])

    def desktop(self, hwnd):
        guid = GUID()
        self.check(self.method(4, c.c_long, w.HWND, c.POINTER(GUID))(self.pointer, hwnd, c.byref(guid)))
        if bytes(guid.data) == bytes(16):
            raise OSError('Windows 尚未分配虚拟桌面标识。')
        return guid

    def move(self, hwnd, guid):
        self.check(self.method(5, c.c_long, w.HWND, c.POINTER(GUID))(self.pointer, hwnd, c.byref(guid)))

    def is_current(self, hwnd):
        current = w.BOOL()
        self.check(self.method(3, c.c_long, w.HWND, c.POINTER(w.BOOL))(self.pointer, hwnd, c.byref(current)))
        return bool(current.value)

    def close(self):
        if self.pointer:
            self.method(2, w.ULONG)(self.pointer)
            self.pointer = c.c_void_p()
        if self.initialized:
            ole.CoUninitialize()
            self.initialized = False


class SingleInstance:
    def __init__(self, name='ArTIEditor.SingleInstance.v1'):
        self.name = name
        self.class_name = name + '.Window'
        self.message = register_message(name + '.Activate')
        self.pending = []
        self.last_activation_error = None
        self.handle = create_mutex(None, False, 'Local\\' + name)
        if not self.handle:
            raise c.WinError(c.get_last_error())
        self.primary = c.get_last_error() != 183
        self.hwnd = None
        self.desktop_manager = None
        self.app = None
        self.window_class = None
        self.proc = None
        self.module = module_handle(None)

    def make_window(self, receiver=False):
        # The second launch only creates an off-screen native helper, never a Tk UI.
        class_name = self.class_name if receiver else self.name + '.Launch.' + str(os.getpid())
        @WNDPROC
        def proc(hwnd, message, wp, lp):
            if receiver and message == 0x4A:  # WM_COPYDATA copies GUID bytes across processes.
                packet = c.cast(lp, c.POINTER(COPYDATA)).contents
                if packet.tag == self.message and packet.size == 16 and packet.data:
                    self.pending.append((wp, GUID.from_buffer_copy(c.string_at(packet.data, 16))))
                    return 1
                return 0
            return default_proc(hwnd, message, wp, lp)
        self.proc = proc
        cls = WNDCLASS(name=class_name, proc=proc, instance=self.module)
        if not register_class(c.byref(cls)):
            raise c.WinError(c.get_last_error())
        self.window_class = class_name
        self.hwnd = create_window(0x08000080 if receiver else 0, class_name, '', 0x80000000 if receiver else 0x00CF0000,
                                  -32000, -32000, 1, 1, None, None, self.module, None)
        if not self.hwnd:
            raise c.WinError(c.get_last_error())

    def launch_desktop(self):
        manager = DesktopManager()
        try:
            candidates = [get_foreground()]
            @ENUMPROC
            def collect(hwnd, _):
                if is_visible(hwnd):
                    candidates.append(hwnd)
                return True
            enum_windows(collect, 0)
            for hwnd in candidates:
                try:
                    if manager.is_current(hwnd):
                        return manager.desktop(hwnd)
                except OSError:
                    pass
            # An empty desktop may have no shell-tracked app. An off-screen,
            # non-activating native probe is sufficient; no Editor UI is created.
            show_window(self.hwnd, 4)
            try:
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    try:
                        return manager.desktop(self.hwnd)
                    except OSError:
                        time.sleep(.05)
                raise OSError('无法获取当前虚拟桌面，原窗口仍保留。')
            finally:
                show_window(self.hwnd, 0)
        finally:
            manager.close()

    def activate_existing(self):
        self.make_window()
        event = create_event(None, True, False, self.event_name(os.getpid()))
        if not event:
            raise c.WinError(c.get_last_error())
        try:
            self.request_activation(event)
        finally:
            close_handle(event)

    def event_name(self, pid):
        return 'Local\\' + self.name + '.Activated.' + str(pid)

    def request_activation(self, event):
        desktop = self.launch_desktop()
        packet = COPYDATA(self.message, 16, c.addressof(desktop))
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            existing = find_window(self.class_name, None)
            if existing:
                pid = w.DWORD()
                window_pid(existing, c.byref(pid))
                allow_foreground(pid.value)
                result = c.c_size_t()
                if send_message(existing, 0x4A, self.hwnd, c.addressof(packet), 2, 10000, c.byref(result)):
                    if result.value == 1:
                        if wait_event(event, 15000) != 0:
                            raise OSError('已有窗口未能及时响应，没有创建第二个窗口。')
                        if get_prop(self.hwnd, self.name + '.Result') != 1:
                            raise OSError('未能移动已有窗口，原窗口和任务仍保留。')
                        return
            time.sleep(0.05)
        raise OSError('应用正在启动或未响应，未创建第二个窗口。请稍后再试。')

    def bring_to_desktop(self, guid):
        app = self.app
        root = get_ancestor(app.winfo_id(), 2)  # GA_ROOT: Tk's native wrapper.
        windows = []
        @ENUMPROC
        def collect(hwnd, _):
            pid = w.DWORD()
            window_pid(hwnd, c.byref(pid))
            if pid.value == os.getpid() and is_visible(hwnd) and hwnd != self.hwnd:
                windows.append(hwnd)
            return True
        enum_windows(collect, 0)
        # Move the root and any live config/input dialogs in their owning process.
        for hwnd in dict.fromkeys([root] + windows):
            self.desktop_manager.move(hwnd, guid)
        target = last_popup(root) or root
        if not is_visible(target):
            target = root
        if is_iconic(root):
            show_window(root, 9)
        if is_iconic(target):
            show_window(target, 9)
        foreground(target)
        # Tk may remap an existing transient after its owner changes desktop.
        # Reapply focus once that remap finishes, keeping the same Tk widgets/state.
        app.after_idle(self.focus_existing_window)

    def focus_existing_window(self):
        app = self.app
        root = get_ancestor(app.winfo_id(), 2)
        modal = app.grab_current()
        target = get_ancestor(modal.winfo_id(), 2) if modal is not None else (last_popup(root) or root)
        foreground(target if is_visible(target) else root)

    def attach(self, app):
        self.app = app
        def poll():
            while self.pending:
                helper, guid = self.pending.pop(0)
                result = 2
                try:
                    if self.desktop_manager is None:
                        self.desktop_manager = DesktopManager()
                    self.bring_to_desktop(guid)
                    result = 1
                except Exception as error:
                    self.last_activation_error = repr(error)
                    app.status.set('无法移动已有窗口：' + str(error))
                finally:
                    pid = w.DWORD()
                    window_pid(helper, c.byref(pid))
                    set_prop(helper, self.name + '.Result', result)
                    event = open_event(2, False, self.event_name(pid.value))
                    if event:
                        set_event(event)
                        close_handle(event)
            app.after(40, poll)
        app.after(40, poll)

    def close(self):
        if self.hwnd:
            destroy_window(self.hwnd)
            self.hwnd = None
        if self.window_class:
            unregister_class(self.window_class, self.module)
            self.window_class = None
        if self.desktop_manager:
            self.desktop_manager.close()
            self.desktop_manager = None
        if self.handle:
            close_handle(self.handle)
            self.handle = None


def run_single_instance(editor_class):
    instance = None
    try:
        instance = SingleInstance()
        if not instance.primary:
            instance.activate_existing()
            return
        instance.make_window(receiver=True)
        app = editor_class()
        instance.attach(app)
        app.mainloop()
    except Exception as error:
        from editor_settings import EditorSettings
        message_box(None, str(error), EditorSettings.local().app_name, 0x10)
    finally:
        if instance:
            instance.close()
