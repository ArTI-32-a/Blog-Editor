"""Reorder Markdown paragraphs with a margin handle."""
from bisect import bisect_right
from dataclasses import dataclass
import re
import tkinter as tk

from article_outline import ACCENT, HEADING
from editor_theme import BG, HOVER, MUTED


@dataclass(frozen=True)
class Block:
    first: int
    last: int
    standalone: bool


class Paragraphs:
    """Take one snapshot on hover. Embedded Tk images never enter the source."""
    def __init__(self, text):
        from body_editor import ASSETS, html_ranges
        self.source = text.get('1.0', 'end-1c')
        self.lines = lines = self.source.split('\n')
        spans = list(text.blocks)
        self.unclosed = bool(spans and spans[-1][1] > len(lines))
        for left, right, display in text.math_ranges:
            a, b = int(left.split('.')[0]), int(right.split('.')[0])
            if display or a != b:
                spans.append((a, b))
        if '<' in self.source:
            starts = [0] + [m.end() for m in re.finditer('\n', self.source)]
            for left, right in html_ranges(self.source):
                a, b = bisect_right(starts, left), bisect_right(starts, right-1)
                if a != b:
                    spans.append((a, b))
        spans.sort(reverse=True)
        self.blocks = []
        row = 1
        while row <= len(lines):
            end = row
            if spans and spans[-1][0] <= row:
                # Nested HTML, math, and fenced code must move as one unit.
                while spans and spans[-1][0] <= end:
                    end = max(end, spans.pop()[1])
                self.blocks.append(Block(row, min(end, len(lines)), True))
            else:
                line = lines[row-1]
                stripped = line.strip()
                if HEADING.match(line) or (stripped.startswith(('<', '!')) and ASSETS.fullmatch(stripped)):
                    self.blocks.append(Block(row, row, True))
                elif stripped:
                    if self.blocks and not self.blocks[-1].standalone and self.blocks[-1].last == row-1:
                        row = self.blocks.pop().first
                    self.blocks.append(Block(row, end, False))
            row = end+1
        self.starts = [block.first for block in self.blocks]

    def at(self, row):
        i = bisect_right(self.starts, row)-1
        if i >= 0 and row <= self.blocks[i].last:
            return i

    def move(self, text, origin, slot):
        """Replace the smallest affected region in a single undo group."""
        dest = slot - (slot > origin)
        if dest == origin or (self.unclosed and max(origin, dest) == len(self.blocks)-1):
            return
        if self.source != text.get('1.0','end-1c'):
            return
        lo, hi = sorted((origin, dest))
        old = self.blocks[lo:hi+1]
        order = old.copy()
        moved = order.pop(origin-lo)
        order.insert(dest-lo, moved)
        pieces = []
        # Removing a heading between two lines must not join its old neighbours.
        if (lo and self.blocks[lo-1].last + 1 == old[0].first
                and not (self.blocks[lo-1].standalone or order[0].standalone)):
            pieces.append('\n')
        for i, block in enumerate(order):
            if i:
                # Keep whitespace in its original slots, except where moving a
                # heading would otherwise merge two unrelated prose paragraphs.
                gap = '\n'.join(['', *self.lines[old[i-1].last:old[i].first-1], ''])
                if gap == '\n' and not (order[i-1].standalone or block.standalone):
                    gap = '\n\n'
                pieces.append(gap)
            if block is moved:
                offset = sum(map(len, pieces))
                if moved.first <= int(text.index('insert').split('.')[0]) <= moved.last:
                    offset += len(text.get(f'{moved.first}.0','insert'))
            pieces.append('\n'.join(self.lines[block.first-1:block.last]))
        if (hi+1 < len(self.blocks) and old[-1].last + 1 == self.blocks[hi+1].first
                and not (order[-1].standalone or self.blocks[hi+1].standalone)):
            pieces.append('\n')
        value = ''.join(pieces)
        start, end = f'{old[0].first}.0', f'{old[-1].last}.end'
        if value != text.get(start,end):
            text.tag_remove('sel','1.0','end')
            text.change(start, end, value, offset)


class ParagraphDrag:
    def __init__(self, text):
        self.text = text
        self.model = self.hover = self.origin = self.scroll_job = None
        self.size = text.winfo_pixels('14p')
        self.step = text.winfo_pixels('12p')
        self.handle = c = tk.Canvas(text, width=self.size, height=self.size, bg=BG,
                                    bd=0, highlightthickness=0, cursor='fleur', takefocus=False)
        r = max(1, round(self.size/16))
        for col in (2, 3):
            for row in (1.5, 2.5, 3.5):
                x, y = round(col*self.size/5), round(row*self.size/5)
                c.create_oval(x-r,y-r,x+r,y+r, outline='', fill=MUTED)
        self.indicator = tk.Frame(text, bg=ACCENT, bd=0)
        c.bind('<Enter>', lambda e: c.configure(bg=HOVER))
        c.bind('<Leave>', lambda e: c.configure(bg=BG))
        c.bind('<MouseWheel>', text.wheel)
        c.bind('<ButtonPress-1>', self.press)
        c.bind('<B1-Motion>', self.drag)
        c.bind('<ButtonRelease-1>', self.release)
        text.bind('<Motion>', self.motion, add='+')
        text.bind('<Leave>', self.leave, add='+')
        text.bind('<Escape>', self.cancel, add='+')
        text.bind('<FocusOut>', self.cancel, add='+')
        text.bind('<ButtonPress-1>', self.cancel, add='+')

    def scrolled(self):
        if self.origin is None and self.hover is not None:
            self.handle.place_forget()
            self.hover = None

    def cancel(self, event=None):
        if self.origin is not None:
            self.origin = None
            self.indicator.place_forget()
            self.stop_scroll()
        self.scrolled()
        self.model = None

    def cleanup(self):
        self.stop_scroll()

    def leave(self, event):
        if not (0 <= event.x < self.text.winfo_width() and 0 <= event.y < self.text.winfo_height()):
            self.scrolled()

    def motion(self, event):
        t = self.text
        if t.mode == 2 or t.selecting or event.state & 0x100 or self.origin is not None:
            return
        if self.model is None:
            self.model = Paragraphs(t)
        i = self.model.at(int(t.index(f'@0,{event.y}').split('.')[0]))
        if i is None or (self.model.unclosed and i == len(self.model.blocks)-1):
            self.scrolled()
            return
        block = self.model.blocks[i]
        last = t.dlineinfo(f'{block.last}.end')
        if last and event.y > last[1]+last[3]:
            self.scrolled()
            return
        if self.hover == i:
            return
        first = t.dlineinfo(f'{block.first}.0')
        size = self.size
        x = t.winfo_pixels(t.cget('padx'))-size
        y = first[1] + min(size//2, max(0, (first[3]-size)//2)) if first else 0
        self.hover = i
        self.handle.place(x=max(1,x),y=max(1,y),bordermode='outside')

    def press(self, event):
        if self.hover is None or self.text.mode == 2:
            return 'break'
        self.text.focus_set()
        self.text.outline.close()
        self.origin = self.hover
        self.dragged = False
        self.press_y = event.y_root
        return 'break'

    def point(self, event):
        return (event.x_root-self.text.winfo_rootx(), event.y_root-self.text.winfo_rooty())

    def target(self, y):
        """Snap to an edge, even if the pointer is over an embedded image."""
        t = self.text
        height = t.winfo_height()
        row = int(t.index(f'@0,{max(0,min(height-1,y))}').split('.')[0])
        i = self.model.at(row)
        if i is None:
            line = t.dlineinfo(f'{row}.0')
            return bisect_right(self.model.starts,row), line[1] if line else y
        block = self.model.blocks[i]
        first, last = t.dlineinfo(f'{block.first}.0'), t.dlineinfo(f'{block.last}.end')
        top, bottom = first[1] if first else 1, last[1]+last[3] if last else height-1
        if y < (top+bottom)//2 or (self.model.unclosed and i == len(self.model.blocks)-1):
            return i, top
        return i+1, bottom

    def drag(self, event):
        if self.origin is not None:
            if not self.dragged and abs(event.y_root-self.press_y) < 3:
                return 'break'
            self.dragged = True
            self.x, self.y = self.point(event)
            self.update()
        return 'break'

    def update(self):
        self.stop_scroll()
        t = self.text
        if not 0 <= self.x < t.winfo_width():
            self.indicator.place_forget()
            return
        slot, y = self.target(self.y)
        h = t.winfo_height()
        if slot in (self.origin, self.origin+1):
            self.indicator.place_forget()
        else:
            inset = t.winfo_pixels(t.cget('padx'))
            self.indicator.place(x=inset, y=max(1,min(h-5,y-2)), relwidth=1,
                                 width=-2*inset, height=max(2,self.size//10), bordermode='outside')
            self.indicator.lift()
        if self.y < self.step or self.y >= h-self.step:
            self.scroll_job = t.after(35, self.scroll)

    def stop_scroll(self):
        if self.scroll_job is not None:
            self.text.after_cancel(self.scroll_job)
            self.scroll_job = None

    def scroll(self):
        self.scroll_job = None
        t = self.text
        before = t.yview()
        t.yview_scroll(-self.step if self.y < self.step else self.step, 'pixels')
        if before != t.yview():
            self.update()

    def release(self, event):
        if self.origin is None:
            return 'break'
        t = self.text
        x, y = self.point(event)
        model, origin = self.model, self.origin
        inside = 0 <= x < t.winfo_width() and 0 <= y < t.winfo_height()
        slot = self.target(y)[0] if self.dragged and inside else None
        self.cancel()
        if slot is not None and t.mode != 2:
            model.move(t, origin, slot)
        return 'break'
