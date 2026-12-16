"""Route only configured Windows shortcuts to the focused Editor control."""
import ctypes as c
from collections import deque
from ctypes import wintypes as w
from tkinter import TclError, messagebox

from single_instance import api, get_foreground, is_iconic, is_visible, kernel, module_handle, user, window_pid

WH_KEYBOARD_LL = 13
KEY_UP, SYS_UP = 0x101, 0x105
CTRL, ALT, SHIFT = 4, 2, 1
VK = {'Enter': 0x0D, 'Left': 0x25, 'Up': 0x26, 'Right': 0x27, 'Down': 0x28,
      **{f'F{n}': 0x6F+n for n in range(1, 13)}}
MODS = {'Ctrl': CTRL, 'Alt': ALT, 'Shift': SHIFT}
KEYSYMS = {vk: name for name, vk in VK.items()}
KEYSYMS[VK['Enter']] = 'Return'


def combinations(keys, blacklist):
    allowed = {}
    for value in set(keys) - set(blacklist) - {''}:
        *mods, name = value.split('+')
        vk = ord(name) if len(name) == 1 else VK[name]
        allowed.setdefault(vk, set()).add(sum(MODS[mod] for mod in mods))
    return allowed


class KeyEvent(c.Structure):
    _fields_ = [('vk', w.DWORD), ('scan', w.DWORD), ('flags', w.DWORD),
                ('time', w.DWORD), ('extra', c.c_size_t)]


Hook = c.WINFUNCTYPE(c.c_ssize_t, c.c_int, w.WPARAM, w.LPARAM)
install = api(user, 'SetWindowsHookExW', w.HANDLE, c.c_int, Hook, w.HMODULE, w.DWORD)
remove = api(user, 'UnhookWindowsHookEx', w.BOOL, w.HANDLE)
pass_on = api(user, 'CallNextHookEx', c.c_ssize_t, w.HANDLE, c.c_int, w.WPARAM, w.LPARAM)
post = api(user, 'PostMessageW', w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
focus = api(user, 'GetFocus', w.HWND)
class_name = api(user, 'GetClassNameW', c.c_int, w.HWND, w.LPWSTR, c.c_int)
state = api(user, 'GetAsyncKeyState', c.c_short, c.c_int)
thread_id = api(kernel, 'GetCurrentThreadId', w.DWORD)
imm = c.WinDLL('imm32')
context = api(imm, 'ImmGetContext', w.HANDLE, w.HWND)
composition = api(imm, 'ImmGetCompositionStringW', c.c_long, w.HANDLE, w.DWORD, c.c_void_p, w.DWORD)
release = api(imm, 'ImmReleaseContext', w.BOOL, w.HWND, w.HANDLE)


def composing(hwnd):
    session = context(hwnd)
    if not session:
        return False
    try:
        return composition(session, 8, None, 0) > 0  # GCS_COMPSTR
    finally:
        release(hwnd, session)


class ForegroundKeys:
    """Install only while this UI thread owns the foreground window.

    Never call Tk inside the hook. Queue matching shortcuts for the focused
    Tk widget with their original modifiers. Never re-inject system input.
    """
    def __init__(self, editor):
        self.editor = editor
        self.thread = thread_id()
        self.root = editor.winfo_id()
        self.callback = Hook(self.filter_event)
        self.handle = None
        self.warned = False
        self.held = {}
        self.pending = deque()
        self.job = None
        self.refresh()
        for event in ('<Activate>', '<Deactivate>', '<FocusIn>', '<FocusOut>'):
            editor.bind_all(event, self.sync, add='+')
        editor.bind('<Destroy>', self.destroyed, add='+')
        self.sync()

    def refresh(self):
        self.attachment = self.editor.attachment_prompt is not None and self.editor.waiting_for_input
        keys = set(self.editor.shortcut_keys.values())
        if self.attachment:
            keys.add('Ctrl+Z')
        self.allowed = combinations(keys, self.editor.blacklist)
        self.held.clear()
        self.pending.clear()

    def in_front(self):
        hwnd = get_foreground()
        return bool(hwnd and window_pid(hwnd, None) == self.thread and is_visible(self.root)
                    and is_visible(hwnd) and not is_iconic(hwnd))

    def sync(self, event=None):
        if self.attachment != (self.editor.attachment_prompt is not None and self.editor.waiting_for_input):
            self.refresh()
        if not self.in_front():
            self.stop()
        elif not self.handle and not self.warned:
            self.handle = install(WH_KEYBOARD_LL, self.callback, module_handle(None), 0)
            if self.handle:
                self.job = self.editor.after(10, self.deliver)
            else:
                self.warned = True
                self.editor.after_idle(lambda: messagebox.showwarning(
                    '快捷键', 'Windows 未能启用前台快捷键拦截。应用内快捷键仍可使用。', parent=self.editor))

    def destroyed(self, event):
        if event.widget is self.editor:
            self.stop()

    def stop(self):
        if self.handle:
            remove(self.handle)
            self.handle = None
        self.held.clear()
        self.pending.clear()
        if self.job is not None:
            self.editor.after_cancel(self.job)
            self.job = None

    def deliver(self):
        # Posting WM_KEYDOWN loses Ctrl/Alt if the physical modifiers have
        # already been released when Windows drains its input queue.
        self.job = None
        if not self.in_front():
            self.stop()
            return
        self.job = self.editor.after(10, self.deliver)
        while self.pending:
            target, vk, mods, up = self.pending.popleft()
            if not self.in_front() or focus() != target:
                continue
            try:
                widget = self.editor.focus_get()
                if widget is None:
                    continue
                flags = (mods & (CTRL | SHIFT)) | (0x20000 if mods & ALT else 0)
                widget.event_generate('<KeyRelease>' if up else '<KeyPress>',
                                      keysym=KEYSYMS.get(vk, chr(vk).lower()),
                                      state=flags, when='now')
            except (KeyError, TclError):
                # A dialog may have closed between key-down and release.
                continue

    def filter_event(self, code, message, address):
        if code == 0 and self.handle and self.in_front():
            key = KeyEvent.from_address(address)
            if key.vk in self.allowed and self.forward(key, message):
                return 1
        return pass_on(None, code, message, address)

    def forward(self, key, message):
        vk = key.vk
        up = message in (KEY_UP, SYS_UP)
        already = vk in self.held
        if up:
            if not already:
                return False
            mods = self.held.pop(vk)
        else:
            if state(0x5B) < 0 or state(0x5C) < 0:  # Windows key combinations
                return False
            mods = (CTRL if state(0x11) < 0 else 0) | (ALT if state(0x12) < 0 else 0)
            if state(0x10) < 0:
                mods |= SHIFT
            if mods not in self.allowed[vk]:
                self.held.pop(vk, None)
                return False
        target = focus()
        if not target or window_pid(target, None) != self.thread:
            return False
        if not up and vk == VK['Enter'] and composing(target):
            return False
        name = c.create_unicode_buffer(64)
        if not class_name(target, name, len(name)):
            return False
        if name.value.startswith('Tk'):
            self.pending.append((target, vk, mods, up))
        else:
            # System file pickers and message boxes use native focus controls.
            flags = 1 | ((key.scan & 255) << 16) | ((key.flags & 1) << 24)
            flags |= ((key.flags & 0x20) << 24) | (already << 30) | (up << 31)
            if not post(target, message, vk, flags):
                return False
        if not up:
            self.held[vk] = mods
        return True
