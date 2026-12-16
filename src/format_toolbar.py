"""Icon-only toolbar for document formatting."""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageFont, ImageTk
from body_editor import CHARACTER_FORMATS, ALIGNMENTS
from editor_theme import HOVER, TEXT


def icon(parent, name, size):
    image = Image.new('RGBA', (72,72))
    draw = ImageDraw.Draw(image)
    ink = TEXT
    if name in ALIGNMENTS:
        alignment = ALIGNMENTS[name]
        for index, y in enumerate((17,30,43,56)):
            width = 44 if index % 2 == 0 or alignment == 'justify' else 29
            x = {'left':14,'right':58-width,'center':(72-width)//2,'justify':14}[alignment]
            draw.rounded_rectangle((x,y,x+width,y+3),radius=2,fill=ink)
    elif name == '清除格式':
        draw.polygon([(12,43),(36,16),(59,36),(36,62),(26,62)],outline=ink,width=4)
        draw.line((24,30,46,50),fill=ink,width=4)
        draw.line((34,62,62,62),fill=ink,width=4)
    else:
        glyph, face = {
            '斜体': ('I','timesi.ttf'), '粗体': ('B','arialbd.ttf'),
            '下划线': ('U','arial.ttf'), '中划线': ('S','arial.ttf'),
            '上标': ('x','arial.ttf'), '下标': ('x','arial.ttf'),
        }[name]
        draw.text((30 if name in ('上标','下标') else 36,35),glyph,
                  font=ImageFont.truetype(face,45),anchor='mm',fill=ink)
        if name == '下划线':
            draw.line((18,58,54,58),fill=ink,width=4)
        elif name == '中划线':
            draw.line((15,36,57,36),fill=ink,width=4)
        elif name in ('上标','下标'):
            draw.text((53,19 if name == '上标' else 52),'2',
                      font=ImageFont.truetype('arial.ttf',25),anchor='mm',fill=ink)
    return ImageTk.PhotoImage(image.resize((size,size), Image.Resampling.LANCZOS),master=parent)


def tooltip(button, name):
    pending = tip = None

    def hide(event=None):
        nonlocal pending, tip
        if pending is not None:
            button.after_cancel(pending)
            pending = None
        if tip is not None:
            tip.destroy()
            tip = None

    def show():
        nonlocal pending, tip
        pending = None
        tip = tk.Toplevel(button)
        tip.overrideredirect(True)
        tip.transient(button.winfo_toplevel())
        label = tk.Label(tip,text=name,background=HOVER,foreground=TEXT,padx=8,pady=4)
        label.pack()
        x = button.winfo_rootx()
        y = button.winfo_rooty()+button.winfo_height()+4
        tip.geometry(f'+{x}+{y}')

    def enter(event):
        nonlocal pending
        hide()
        pending = button.after(450,show)

    button.bind('<Enter>',enter)
    for sequence in ('<Leave>','<ButtonPress>','<Destroy>'):
        button.bind(sequence,hide,add='+')


def formatting_toolbar(parent, editor):
    row = ttk.Frame(parent)
    row.pack(fill='x',pady=(0,6))
    column = 0
    size = max(16,round(21*editor.ui_scale))
    for index, group in enumerate((('清除格式',), CHARACTER_FORMATS, ALIGNMENTS)):
        if index:
            ttk.Separator(row,orient='vertical').grid(row=0,column=column,sticky='ns',padx=6,pady=4)
            column += 1
        for name in group:
            row.columnconfigure(column,weight=1,uniform='format')
            picture = icon(row,name,size)
            button = ttk.Button(row,style='Format.TButton',image=picture,
                                command=lambda action=name: editor.body_editor.format_selection(action))
            button.picture = picture
            button.grid(row=0,column=column,sticky='ew',padx=1)
            tooltip(button,name)
            column += 1
    return row
