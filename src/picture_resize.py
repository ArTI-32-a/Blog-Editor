"""Resize a displayed picture, committing one source edit on mouse release."""
from html import escape, unescape
import re
import tkinter as tk

from PIL import Image, ImageTk

from editor_theme import BG


# Match entire attributes so an alt or title containing "style=" stays intact.
ATTR = re.compile(r'''\s+([^\s=/>]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)''')
SIZE = re.compile(r'(?i)(?:^|;)\s*(width|max-width)\s*:\s*(\d+(?:\.\d+)?)\s*(%|px)\s*(?=;|$)')
PROPERTY = re.compile(r'(?i)(^|;)(\s*)(width|max-width|height)(\s*:\s*)[^;]*')
ACCENT = '#45ce9e'


def column_width(text):
    pad = sum(text.winfo_pixels(text.cget(k)) for k in ('padx','borderwidth','highlightthickness'))
    return max(1, text.winfo_width()-2*pad-4)  # image_create uses 2 px per side


def display_width(column, style):
    sizes = {}
    for prop, amount, unit in SIZE.findall(style or ''):
        sizes[prop.lower()] = round(min(100, float(amount))*column/100 if unit == '%'
                                    else min(column, float(amount)))
    explicit = 'width' in sizes
    limit = sizes.get('max-width', column if explicit else int(column*.8))
    return max(1, min(sizes.get('width', column), limit)), explicit


def resized_source(raw, percent):
    """Keep existing HTML attributes, including their original quoting and order."""
    if raw.startswith('!'):
        # Standard Markdown image syntax has no width field.
        from body_editor import ASSETS
        match = ASSETS.fullmatch(raw)
        if match is None or not match['url']:
            return raw
        src = escape(unescape(match['url'].strip('<>')))
        alt = escape(unescape(raw[raw.index('[')+1:raw.index('](')]))
        title = re.search(r'\s+"([^"]*)"\)$', raw)
        extra = f' title="{escape(unescape(title[1]))}"' if title else ''
        raw = f'<img src="{src}" alt="{alt}"{extra} />'
    attr = next((m for m in ATTR.finditer(raw) if m[1].lower() == 'style'), None)
    token = attr[2] if attr else ''
    quote = token[:1] if token.startswith(('"',"'")) else '"'
    css = token[1:-1] if token.startswith(('"',"'")) else token
    values = {'width': f'{percent}%', 'max-width': f'{percent}%', 'height': 'auto'}
    seen = set()

    def change(m):
        name = m[3].lower()
        seen.add(name)
        return ''.join(m.groups()) + values[name]

    css = PROPERTY.sub(change, css)
    for name, value in values.items():
        if name not in seen:
            css = css.rstrip()
            if css and not css.endswith(';'):
                css += ';'
            css += (' ' if css else '') + f'{name}: {value};'
    if attr:
        return raw[:attr.start(2)] + quote + css + quote + raw[attr.end(2):]
    end = re.search(r'\s*/?>$', raw).start()
    return raw[:end] + f' style="{css}"' + raw[end:]


class PictureResize:
    def __init__(self, text):
        self.text = text
        self.targets = {}
        self.key = self.drag = self.preview = self.job = None
        self.handles = {}
        self.size = max(9, text.winfo_pixels('7p'))
        for x, y in ((-1,-1),(1,-1),(-1,1),(1,1)):
            cursor = 'size_nw_se' if x == y else 'size_ne_sw'
            handle = tk.Frame(text, bg=BG, highlightbackground=ACCENT,
                              highlightthickness=max(2,self.size//5), cursor=cursor)
            handle.bind('<ButtonPress-1>', lambda e, dx=x, dy=y: self.press(e, dx, dy))
            handle.bind('<B1-Motion>', self.motion)
            handle.bind('<ButtonRelease-1>', self.release)
            handle.bind('<MouseWheel>', text.wheel)
            self.handles[x,y] = handle
        self.label = tk.Label(text, bg=BG, fg=ACCENT, padx=6, pady=2)
        text.bind('<Motion>', self.hover, add='+')
        text.bind('<Leave>', self.leave, add='+')
        for event in ('<Escape>', '<FocusOut>', '<ButtonPress-1>', '<Configure>'):
            text.bind(event, self.cancel, add='+')

    def reset(self):
        self.targets.clear()
        self.cancel()

    def cleanup(self):
        if self.job is not None:
            self.text.after_cancel(self.job)
        self.targets.clear()
        self.drag = self.preview = self.job = None

    def cancel(self, event=None):
        if self.job is not None:
            self.text.after_cancel(self.job)
            self.job = None
        if self.key is not None:
            if self.preview is not None and self.key in self.targets:
                self.text.image_configure(self.key, image=self.targets[self.key][1])
            self.key = self.drag = self.preview = None
            self.label.place_forget()
            for handle in self.handles.values():
                handle.place_forget()

    def leave(self, event):
        if not (0 <= event.x < self.text.winfo_width() and 0 <= event.y < self.text.winfo_height()):
            self.cancel()

    def scrolled(self):
        if self.key and self.drag is None:
            self.cancel()

    def hover(self, event):
        t = self.text
        if not self.targets or self.drag or t.selecting or event.state & 0x100:
            return
        index = t.index(f'@{event.x},{event.y}')
        # Text image instance names are stable across local edits above a picture.
        item = t.tk.call(t.native, 'dump', '-image', index, index+' +1 indices')
        key = item[1] if item else None
        if key not in self.targets:
            self.cancel()
            return
        box = t.bbox(key)
        if not box or not (box[0] <= event.x < box[0]+box[2] and box[1] <= event.y < box[1]+box[3]):
            self.cancel()
            return
        if key != self.key:
            self.key = key
            self.place(box)

    def place(self, box):
        x, y, w, h = box
        size = min(self.size, max(5,min(w,h)//3))
        for (dx,dy), handle in self.handles.items():
            left = x if dx < 0 else x+w-size
            top = y if dy < 0 else y+h-size
            handle.place(x=left,y=top,width=size,height=size,bordermode='outside')
        if self.drag:
            self.label.configure(text=f'{self.percent}%')
            self.label.place(x=x+w//2,y=max(0,y)+4,anchor='n',bordermode='outside')

    def press(self, event, dx, dy):
        if self.key not in self.targets:
            return
        self.text.focus_set()
        self.text.outline.close()
        photo = self.targets[self.key][1]
        self.drag = event.x_root, event.y_root, dx, dy, ImageTk.getimage(photo)
        self.percent = None
        return 'break'

    def motion(self, event):
        if not self.drag:
            return
        x,y,dx,dy,image = self.drag
        dw, dh = (event.x_root-x)*dx, (event.y_root-y)*dy
        w,h = image.size
        # Respect a horizontal/vertical pull even on very tall or wide images.
        if abs(dw) > 3*abs(dh):
            scale = 1 + dw/w
        elif abs(dh) > 3*abs(dw):
            scale = 1 + dh/h
        else:
            scale = 1 + (dw*w + dh*h)/(w*w + h*h)
        column = column_width(self.text)
        limit = max(1,min(100,int(4096*w*100/(h*column))))
        percent = max(1,min(limit,round(w*scale*100/column)))
        if abs(round(column*percent/100)-w) < max(2,column/200):
            percent = None
        if percent != self.percent:
            self.percent = percent
            if self.job is None:
                self.job = self.text.after(22,self.draw)
        return 'break'

    def draw(self):
        self.job = None
        if self.percent is None:
            self.text.image_configure(self.key,image=self.targets[self.key][1])
            self.preview = None
            self.label.place_forget()
            box = self.text.bbox(self.key)
            if box:
                self.place(box)
            return
        image = self.drag[-1]
        w = max(1, round(column_width(self.text)*self.percent/100))
        h = max(1, round(w*image.height/image.width))
        scaled = image.resize((w,h), Image.Resampling.BILINEAR)
        self.preview = ImageTk.PhotoImage(scaled,master=self.text)
        self.text.image_configure(self.key,image=self.preview)
        box = self.text.bbox(self.key)
        if box:
            self.place(box)

    def release(self, event):
        if self.drag is None or self.percent is None:
            self.cancel()
            return 'break'
        t = self.text
        start = t.source_index(self.key)
        raw, _ = self.targets[self.key]
        updated = resized_source(raw, self.percent)
        self.cancel()
        t.clear_photos()
        end = f'{start} + {len(raw)} chars'
        if updated != raw and t.get(start,end) == raw:
            t.tag_remove('sel','1.0','end')
            t.formatting = True
            try:
                t.change(start,end,updated)
            finally:
                t.formatting = False
        else:
            t.render()
        return 'break'
