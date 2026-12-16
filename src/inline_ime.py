"""Inline Windows IME composition for the application's Tk input fields."""
import ctypes as C
from ctypes import wintypes as W
import tkinter as tk
from tkinter import ttk, font

SUBCLASS = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, C.c_size_t, C.c_ssize_t, C.c_size_t, C.c_size_t)
controls = C.windll.comctl32
controls.DefSubclassProc.argtypes = [W.HWND,W.UINT,C.c_size_t,C.c_ssize_t]
controls.DefSubclassProc.restype = C.c_ssize_t
controls.SetWindowSubclass.argtypes = [W.HWND,SUBCLASS,C.c_size_t,C.c_size_t]
controls.RemoveWindowSubclass.argtypes = [W.HWND,SUBCLASS,C.c_size_t]
imm = C.windll.imm32
imm.ImmGetContext.restype = W.HANDLE
imm.ImmGetCompositionStringW.argtypes = [W.HANDLE,W.DWORD,C.c_void_p,W.DWORD]
user = C.windll.user32
user.GetFocus.restype = W.HWND


class InlineIME:
    def __init__(self, root):
        self.root = root
        self.field = self.label = None
        self.handles = set()
        self.callback = SUBCLASS(self.message)
        root.bind_all('<FocusIn>', self.focus, add='+')
        root.bind_all('<FocusOut>', self.blur, add='+')

    def focus(self, event):
        if not isinstance(event.widget, (tk.Text, tk.Entry, ttk.Entry)):
            return
        self.field = event.widget
        for hwnd in {user.GetFocus(), self.field.winfo_id()} - {None, 0}:
            if hwnd not in self.handles and controls.SetWindowSubclass(hwnd,self.callback,id(self),0):
                self.handles.add(hwnd)

    def clear(self):
        if self.label:
            self.label.destroy()
            self.label = None

    def blur(self, event):
        if event.widget is self.field:
            self.clear()
            self.field = None

    def show(self, hwnd):
        field = self.field
        context = W.HANDLE(imm.ImmGetContext(W.HWND(hwnd)))
        if not context:
            return False
        try:
            size = imm.ImmGetCompositionStringW(context,8,None,0)
            if size <= 0:
                self.clear()
                return True
            buf = C.create_string_buffer(size)
            imm.ImmGetCompositionStringW(context,8,buf,size)
            value = buf.raw.decode('utf-16-le')
        finally:
            imm.ImmReleaseContext(W.HWND(hwnd),context)
        return self.display(field, value)

    def display(self, field, value):
        box = field.bbox('insert')
        if not box:
            return False
        face = field.cget('font') or 'TkDefaultFont'
        if isinstance(field, tk.Text):
            for tag in field.tag_names('insert'):
                face = field.tag_cget(tag,'font') or face
            fg, bg = field.cget('foreground'), field.cget('background')
        else:
            style = ttk.Style(field)
            if isinstance(field, ttk.Entry):
                kind = field.cget('style') or field.winfo_class()
                fg = style.lookup(kind,'foreground') or '#e6edf3'
                bg = style.lookup(kind,'fieldbackground') or '#0d1117'
            else:
                fg, bg = field.cget('foreground'), field.cget('background')
        if self.label is None:
            # Use the actual Text as parent (ScrolledText delegates geometry to its frame).
            self.label = tk.Label(field, borderwidth=0,highlightthickness=0,padx=0,pady=0,anchor='w')
        self.label.configure(text=value,font=face,fg=fg,bg=bg)
        self.label.place(x=box[0],y=box[1],height=max(box[3],font.Font(root=field,font=face).metrics('linespace')))
        self.label.lift()
        from body_editor import position_windows_ime
        position_windows_ime(field,box[0],box[1],box[3])
        return True

    def message(self, hwnd, msg, wp, lp, ident, data):
        try:
            if msg == 0x82:
                controls.RemoveWindowSubclass(hwnd,self.callback,ident)
                self.handles.discard(hwnd)
            elif self.field is not None and hwnd == user.GetFocus():
                if msg == 0x10D:  # WM_IME_STARTCOMPOSITION
                    return 0
                if msg == 0x10F:  # Keep native commit handling.
                    if lp & 0x800:
                        self.clear()
                        if lp & 8:
                            self.field.after_idle(lambda: self.field and self.show(hwnd))
                    elif lp & 8 and self.show(hwnd):
                        return 0
                if msg == 0x10E:
                    self.clear()
                if msg == 0x281 and wp:
                    lp &= ~0x80000000  # We draw composition, the IME draws its candidate list.
        except (tk.TclError, ValueError, OSError):
            pass
        return controls.DefSubclassProc(hwnd,msg,wp,lp)
