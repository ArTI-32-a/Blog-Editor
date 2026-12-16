"""Display selected line breaks without inserting characters into Markdown."""
import tkinter as tk


class LineEndHighlights:
    """Keep Tk's continuous sel range for copy, delete and undo."""

    def __init__(self, text):
        self.text = text
        self.job = None
        self.markers = []
        self.active = 0
        self.masks = {}
        for style in ('prose', 'code', 'language'):
            color = (text.cget('background') if style == 'prose'
                     else text.tag_cget(style, 'background'))
            tag = 'end_' + style
            text.tag_configure(tag, background=color)
            self.masks[style] = tag
        for event in ('<<Selection>>', '<FocusIn>', '<FocusOut>', '<Configure>'):
            text.bind(event, self.queue, add='+')

    def cancel(self):
        if self.job is not None:
            self.text.after_cancel(self.job)
            self.job = None

    def queue(self, event=None):
        if self.job is None and (self.active or self.text.tag_ranges('sel')):
            self.job = self.text.after_idle(self.draw)

    def marker(self, i):
        if i == len(self.markers):
            bar = tk.Frame(self.text, borderwidth=0, highlightthickness=0, cursor='xterm')
            bar.bind('<MouseWheel>', self.text.wheel)
            # A click on the marker belongs to the text at the same position.
            for pattern in ('<ButtonPress-1>', '<B1-Motion>', '<ButtonRelease-1>'):
                bar.bind(pattern, lambda e, p=pattern: self.text.event_generate(
                    p, x=e.x_root-self.text.winfo_rootx(), y=e.y_root-self.text.winfo_rooty(),
                    state=e.state, time=e.time))
            self.markers.append(bar)
        return self.markers[i]

    def selected_rows(self):
        """Only selected, visible line breaks need a marker, even on Ctrl+A."""
        text = self.text
        selection = text.tag_ranges('sel')
        if len(selection) != 2:
            return ()
        first, stop = (int(str(i).split('.')[0]) for i in selection)
        if first == stop:
            return ()
        top = int(text.index('@0,0').split('.')[0])
        bottom = int(text.index(f'@0,{text.winfo_height()}').split('.')[0])
        return range(max(top, first), min(stop, bottom+1))

    def draw(self):
        self.job = None
        text = self.text
        rows = self.selected_rows()
        if not rows and not self.active:
            return
        ranges = {tag: [] for tag in self.masks.values()}
        count = 0
        width = max(3, text.winfo_pixels('3p'))
        color = text.cget('selectbackground' if text.focus_get() is text else 'inactiveselectbackground')
        for row in rows:
            end = f'{row}.end'
            box = text.bbox(end)
            if not box or not box[2] or not box[3]:
                continue  # Hidden Markdown separator or offscreen line.
            tags = text.tag_names(end)
            style = 'language' if 'language' in tags else 'code' if 'code' in tags else 'prose'
            spans = ranges[self.masks[style]]
            start = text.index(end)
            # Tk coalesces adjacent ranges for consecutive empty rows.
            if spans and spans[-1] == start:
                spans.pop()
            else:
                spans.append(start)
            spans.append(f'{row+1}.0')
            x, y, w, h = box
            bar = self.marker(count)
            bar.configure(background=color)
            bar.place(x=x, y=y, width=min(w, width), height=h, bordermode='outside')
            count += 1
        for bar in self.markers[count:self.active]:
            bar.place_forget()
        self.active = count
        # A higher-priority background covers Tk's full-width selection fill.
        for tag, spans in ranges.items():
            old = list(map(str, text.tag_ranges(tag)))
            if old == spans:
                continue
            if old:
                text.tag_remove(tag, '1.0', 'end')
            if spans:
                text.tag_raise(tag)
                text.tag_add(tag, *spans)
