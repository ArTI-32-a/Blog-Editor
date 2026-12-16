"""Match the native Windows composition font to the focused Tk field."""
import ctypes as ct
from ctypes import wintypes as wt
from tkinter import font


class LogFont(ct.Structure):
    _fields_ = [
        ('height', wt.LONG), ('width', wt.LONG), ('escapement', wt.LONG),
        ('orientation', wt.LONG), ('weight', wt.LONG), ('italic', wt.BYTE),
        ('underline', wt.BYTE), ('strikeout', wt.BYTE), ('charset', wt.BYTE),
        ('out_precision', wt.BYTE), ('clip_precision', wt.BYTE),
        ('quality', wt.BYTE), ('pitch_family', wt.BYTE), ('face', wt.WCHAR * 32),
    ]


get_focus = ct.windll.user32.GetFocus
get_focus.restype = wt.HWND
imm = ct.windll.imm32
imm.ImmGetContext.argtypes = [wt.HWND]
imm.ImmGetContext.restype = wt.HANDLE
imm.ImmReleaseContext.argtypes = [wt.HWND, wt.HANDLE]
imm.ImmSetCompositionFontW.argtypes = [wt.HANDLE, ct.POINTER(LogFont)]


def match_composition_font(widget, spec=None):
    hwnd = get_focus()
    if not hwnd or widget.focus_get() is not widget:
        return
    spec = spec or widget.cget('font') or 'TkDefaultFont'
    key = (hwnd, str(spec), widget.winfo_fpixels('1i'))
    if getattr(widget, '_ime_font', None) == key:
        return
    actual = font.Font(root=widget, font=spec).actual()
    size = actual['size']
    pixels = round(widget.winfo_fpixels(f'{size}p')) if size > 0 else -size
    context = imm.ImmGetContext(hwnd)
    if not context:
        return
    try:
        config = LogFont()
        config.height = -max(1, pixels)
        config.weight = 700 if actual['weight'] == 'bold' else 400
        config.italic = actual['slant'] == 'italic'
        config.charset = 1
        config.face = actual['family'][:31]
        if imm.ImmSetCompositionFontW(context, ct.byref(config)):
            widget._ime_font = key
    finally:
        imm.ImmReleaseContext(hwnd, context)


def focus_input(event):
    from tkinter import Text, Entry, ttk
    widget = event.widget
    if isinstance(widget, (Text, Entry, ttk.Entry)):
        widget._ime_font = None
        widget.after_idle(lambda: widget.winfo_exists() and match_composition_font(widget))
