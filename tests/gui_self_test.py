"""Integration check shipped with the application for --gui-self-test."""
import json
from pathlib import Path
import sys
from tkinter import messagebox, simpledialog, ttk

from tkinterdnd2 import COPY, REFUSE_DROP

from editor_settings import EditorSettings
from editor_theme import BG
from engine.core import AttachmentPrompt, BACK, read, split_document
from engine.tasks import CATEGORIES


def check_new_article(app, content, press):
    """Use the actual hotkeys, tab and form. Only substitute the native path chooser."""
    import document_save
    from tkinter import filedialog

    ctf, note = content / 'CTF/Crypto.md', content / 'Knw/example.md'
    ctf.parent.mkdir()
    note.parent.mkdir()
    original_dialog, original_review = filedialog.asksaveasfilename, document_save.review
    choices = iter(('', str(ctf), str(ctf), str(note)))
    filedialog.asksaveasfilename = lambda **kw: next(choices)
    confirmations = iter((False, True, True))
    errors = []

    def review(*args, **kwargs):
        window = original_review(*args, **kwargs)
        window.geometry('+10000+10000')
        def submit():
            try:
                box = window.winfo_children()[0]
                cancel, confirm = box.winfo_children()[1].winfo_children()
                if not next(confirmations):
                    cancel.invoke()
                    return
                if 'Knw/' in window.title():
                    assert confirm.instate(['disabled'])
                    cards = box.winfo_children()[2].winfo_children()[0].winfo_children()
                    cards[-1].winfo_children()[-1].insert(0, '测试科目')
                assert confirm.instate(['!disabled'])
                confirm.invoke()
            except Exception as exc:
                errors.append(exc)
                window.destroy()
        window.after(20, submit)
        return window

    document_save.review = review
    try:
        press(app, '<Control-n>')
        t, slot = app.body_editor, app.document_path
        assert app.writing.untitled and app.grab_current() is None
        assert app.save_as_button.winfo_ismapped() and app.save_button.winfo_ismapped()
        t.insert('end-1c', '未命名正文')
        assert app.writing.save_draft() and not slot.exists()
        assert slot in document_save.pending_drafts(content)
        press(t, '<Control-s>')
        assert app.writing.untitled and not ctf.exists() and t.edit_modified()
        app.save_button.invoke()
        assert app.writing.untitled and not ctf.exists() and t.edit_modified()
        press(t, '<Control-s>')
        assert not errors, errors
        assert app.document_path == app.writing.path == app.desk.active == ctf
        assert slot not in app.desk.pages and not document_save.pending_drafts(content)
        assert split_document(read(ctf))[0]['type'] == 'Crypto'
        assert split_document(read(ctf))[2] == '未命名正文'
        t.insert('end-1c', ' · 副本')
        press(t, '<Control-Shift-s>')
        assert not errors, errors
        assert app.document_path == app.writing.path == app.desk.active == note
        assert split_document(read(note))[0]['subject'] == '测试科目'
        assert 'type' not in split_document(read(note))[0]
        assert '副本' in read(note) and '副本' not in read(ctf)
        t.insert('end-1c', ' · 再次保存')
        assert app.desk.book.tab(app.desk.pages[note], 'text').startswith('●')
        press(t, '<Control-s>')
        assert '再次保存' in read(note) and not t.edit_modified()
        press(t, '<Control-n>')
        assert app.writing.untitled and len(app.desk.pages) == 2
        draft = app.document_path
        app.body_editor.insert('1.0', '独立草稿')
        ask = messagebox.askyesnocancel
        try:
            messagebox.askyesnocancel = lambda *args, **kwargs: False
            app.desk.close()
        finally:
            messagebox.askyesnocancel = ask
        assert app.body_editor is t and app.document_path == note
        assert draft in document_save.pending_drafts(content)
        app.new_document(draft)
        assert app.body_editor.get('1.0', 'end-1c') == '独立草稿'
        assert app.body_editor.edit_modified() and not draft.exists()
        app.body_editor.edit_modified(False)
        app.desk.close()
        keys = {**app.shortcut_keys, '新建文章': 'F8', '另存为': 'F9'}
        app.store_shortcuts(keys, app.blacklist)
        press(t, '<F8>')
        assert app.writing.untitled
        assert 'F9' in app.save_as_button.cget('text')
        called = []
        filedialog.asksaveasfilename = lambda **kw: called.append(kw) or ''
        press(app.body_editor, '<F9>')
        assert len(called) == 1
        app.store_shortcuts({**keys, '新建文章': 'Ctrl+N', '另存为': 'Ctrl+Shift+S'}, app.blacklist)
        app.show_categories()
        app.update()
        assert app.page == 'categories'
    finally:
        filedialog.asksaveasfilename, document_save.review = original_dialog, original_review


def check_app_name(app):
    """Renaming works even before a blog is selected."""
    def controls():
        app.settings_button.invoke()
        app.update()
        dialog = app.grab_current()
        assert dialog.title() == app.app_name + ' 设置'

        def children(root):
            for widget in root.winfo_children():
                yield widget
                yield from children(widget)
        buttons = {b.cget('text'): b for b in children(dialog) if isinstance(b, ttk.Button)}
        name = next(w for w in children(buttons['恢复默认'].master) if isinstance(w, ttk.Entry))
        assert buttons['保存'].winfo_ismapped()
        return name, buttons

    assert app.title() == 'Editor'
    name, buttons = controls()
    name.delete(0, 'end')
    name.insert(0, '  同学笔记  ')
    buttons['保存'].invoke()
    assert app.title() == '同学笔记' and app.settings_button.cget('text') == '同学笔记 设置'
    assert EditorSettings(app.settings.home).app_name == '同学笔记'
    assert 'project' not in app.settings.data
    name, buttons = controls()
    buttons['恢复默认'].invoke()
    assert name.get() == 'Editor'
    buttons['取消'].invoke()
    assert app.title() == '同学笔记'
    name, buttons = controls()
    name.delete(0, 'end')
    buttons['保存'].invoke()
    assert app.title() == 'Editor' and EditorSettings(app.settings.home).app_name == 'Editor'


def run(Editor, REGIONS, UI_TASKS):
    app = Editor(visible=False)

    def press(widget, sequence):
        # Tk routes generated key events to the focused widget.
        import time
        deadline = time.monotonic() + 2
        while True:
            widget.update()
            widget.focus_force()
            widget.update()
            if widget.focus_get() is widget:
                break
            if time.monotonic() >= deadline:
                raise AssertionError(f'Cannot focus {widget} for {sequence}')
            time.sleep(0.01)
        widget.event_generate(sequence, when='now')
        app.update()

    try:
        assert app.page == 'categories'
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            app.settings = EditorSettings(Path(temp))
            (Path(temp) / 'package.json').write_text('{}', encoding='utf8')
            content = Path(temp).resolve() / 'src/content'
            content.mkdir(parents=True)
            (content / '_Prepare').mkdir()
            (content / '_hidden.md').touch()
            (content / 'a_b.md').touch()
            app.geometry('900x620+10000+10000')
            app.deiconify()
            app.update()
            check_app_name(app)
            app.project.set(temp)
            assert app.open_editor_hint.get() == '(Ctrl + E)'
            press(app, '<Control-e>')
            dialog = app.grab_current()
            dialog.geometry('+10000+10000')
            body = dialog.winfo_children()[0]
            buttons = body.winfo_children()[-1].winfo_children()
            original = simpledialog.askstring
            try:
                simpledialog.askstring = lambda *a, **kw: '测试'
                buttons[1].invoke()
                dialog.update()
                tree = body.winfo_children()[1].winfo_children()[0]
                tree.focus_force()
                dialog.update()
                press(tree, '<Escape>')
                dialog.update()
                assert tree.exists('测试') and tree.exists('a_b.md')
                assert not tree.exists('_Prepare') and not tree.exists('_hidden.md')
                assert not tree.selection()
                press(tree, '<Up>')
                assert tree.selection() == ('a_b.md',)
                press(tree, '<Down>')
                assert tree.selection() == ('测试',)
                press(tree, '<Escape>')
                dialog.update()
                assert tree.exists('测试') and dialog.winfo_exists()
                toggle = body.winfo_children()[0].winfo_children()[1]
                toggle.invoke()
                assert tree.exists('_Prepare') and tree.exists('_hidden.md')
                tree.selection_set('_Prepare')
                buttons[2].invoke()
                toggle.invoke()
                assert tree.exists('测试') and not tree.exists('_Prepare')
                tree.selection_set('测试')
                buttons[2].invoke()
                buttons[0].invoke()
                form = app.grab_current().winfo_children()[0]
                confirm = form.winfo_children()[1].winfo_children()[1]
                cards = form.winfo_children()[2].winfo_children()[0].winfo_children()
                assert confirm.instate(['disabled'])
                for card, value in zip(cards, ('测试', 'published', '2026-02-30', '[]')):
                    card.winfo_children()[-1].insert(0, value)
                assert confirm.instate(['disabled'])
                date = cards[2].winfo_children()[-1]
                date.delete(0, 'end')
                date.insert(0, '2026-12-04')
                assert confirm.instate(['!disabled'])
                app.update()
                date.focus_force()
                app.update()
                press(date, '<Return>')
                assert confirm.winfo_exists()
                form.winfo_toplevel().focus_force()
                app.update()
                press(form.winfo_toplevel(), '<Return>')
            finally:
                simpledialog.askstring = original
            assert app.document_path == content / '测试/测试.md'
            assert app.document_path.is_file()
            header = read(app.document_path)
            assert app.body_editor.get('1.0', 'end-1c') == ''
            text = app.body_editor
            import blog_preview
            assert Path(blog_preview.__file__).with_suffix('.mjs').is_file()
            assert app.desk.active == app.document_path and text.writing_tools
            assert app.resources.document == app.document_path
            app.update()
            text.focus_force()
            app.update()
            for _ in range(3):
                press(text, '<Control-z>')
            assert not text.edit_modified()
            text.insert('1.0', '测试')
            for _ in range(3):
                press(text, '<Control-z>')
            assert text.get('1.0', 'end-1c') == ''
            text.edit_redo()
            text.edit_redo()
            assert text.get('1.0', 'end-1c') == '测试'
            text.edit_undo()
            text.edit_reset()
            app.configure_keys()
            settings = app.grab_current()
            frame = settings.winfo_children()[0]
            heading_key = frame.winfo_children()[1].winfo_children()[7]
            save_keys = frame.winfo_children()[-1].winfo_children()[1]
            heading_key.invoke()
            press(settings, '<Control-f>')
            assert save_keys.instate(['disabled'])
            heading_key.invoke()
            press(settings, '<F8>')
            save_keys.invoke()
            assert json.loads(app.settings.path.read_text('utf8'))['shortcuts']['标题 3'] == 'F8'
            press(text, '<F8>')
            assert text.get('1.0','end-1c') == '### '
            press(text, '<Control-Alt-Key-0>')
            app.configure_keys()
            footer = app.grab_current().winfo_children()[0].winfo_children()[-1]
            footer.winfo_children()[0].invoke()
            footer.winfo_children()[1].invoke()
            press(text, '<Control-Alt-Key-3>')
            assert text.get('1.0','end-1c') == '### '
            press(text, '<Control-Alt-Key-0>')
            press(text, '<Control-f>')
            field = app.grab_current().winfo_children()[0]
            preview = app.grab_current().winfo_children()[1]
            field.insert('1.0', r'(k = \frac{3x_1^2}{2y_1} \pmod p)')
            app.update()
            preview.event_generate('<Configure>')
            app.update()
            assert preview.photo is not None and preview.photo.height() > 10
            field.delete('1.0','end')
            field.insert('1.0', r'x_0=8S \mod 11')
            press(field, '<Control-Return>')
            text.render()
            assert len(text.photos) == 1
            press(text, '<Return>')
            press(text, '<Control-Alt-d>')
            text.insert('insert', '# code')
            text.render()
            assert text.blocks and len(text.photos) == 1
            assert 1 in text.code_rows.values()
            assert text.tag_ranges('syntax_comment')
            text.delete('1.0','end')
            text.insert('insert','x^2')
            press(text, '<Control-Alt-f>')
            press(app.grab_current().winfo_children()[0], '<Control-Return>')
            press(text, '<Return>')
            text.render()
            assert len(text.photos) == 1
            text.delete('1.0','end')
            from types import SimpleNamespace
            target_dir = content / 'Other Folder'
            target_dir.mkdir()
            target = target_dir / 'target.md'
            target.touch()
            app.refresh_directory_tree()
            tree = app.directory_tree
            root_item = tree.get_children()[0]
            assert tree.item(root_item, 'text') == 'content'
            other = next(item for item in tree.get_children(root_item)
                         if tree.item(item, 'text') == target_dir.name)
            app.open_tree_node(other)
            tree.selection_set(tree.get_children(other)[0])
            _, _, data = app.drag_content_file(None)
            event = SimpleNamespace(data=app.tk.call('list', *data),
                                    x_root=text.winfo_rootx()+10, y_root=text.winfo_rooty()+10)
            assert text.drop_files(event) == COPY
            assert '[target.md](../Other%20Folder/target.md)' in text.get('1.0','end-1c')
            text.delete('1.0','end')
            items = app.formatting_row.winfo_children()
            buttons = [item for item in items if isinstance(item, ttk.Button)]
            assert len(buttons) == 11 and sum(isinstance(item, ttk.Separator) for item in items) == 2
            assert all(button.cget('image') and not button.cget('text') for button in buttons)
            fence = chr(96)*3
            sample_code = 'before\n\n'+fence+'python\nprint(1)\n'+fence+'\n\nafter'
            text.insert('1.0',sample_code)
            text.render()
            anchor = text.tk.call('tk::TextAnchor',text._w)
            text.mark_set(anchor,'4.3')
            assert text.code_selection('4.3','7.2') == ('4.3','4.8')
            text.drag_bounds = text.code_bounds('4.3')
            text.mark_set('insert','7.0')
            assert text.index('insert') == '4.8'
            text.mark_set('insert','1.0')
            assert text.index('insert') == '4.0'
            text.drag_bounds = None
            # Check the selection before Tk gets an idle cycle to repaint it.
            text.see('4.3')
            app.update()
            x, y, _, h = text.bbox('4.3')
            text.event_generate('<ButtonPress-1>', x=x+1, y=y+h//2)
            assert text.drag_bounds == ('4.0', '4.8')
            top = text.index('@0,0'), text.dlineinfo('@0,0')[1]
            for outside, limit, span in ((text.winfo_height()+60, '4.8', ('4.3','4.8')),
                                         (-60, '4.0', ('4.0','4.3'))):
                text.event_generate('<Leave>', state=256, x=x, y=outside)
                for dx in range(6):
                    text.event_generate('<B1-Motion>', x=x+dx, y=outside)
                    assert text.index('insert') == limit
                    assert tuple(map(str, text.tag_ranges('sel'))) == span
                    assert text.selection_job is None and text.drag_scroll_job is None
                app.update()
                assert (text.index('@0,0'), text.dlineinfo('@0,0')[1]) == top
                text.event_generate('<Enter>', state=256, x=x, y=y+h//2)
            text.event_generate('<ButtonRelease-1>', x=x, y=y+h//2)
            assert text.drag_bounds is None
            text.tag_remove('sel', '1.0', 'end')
            text.mark_set('insert', '4.3')
            press(text, '<Control-Shift-End>')
            assert text.index('insert') == '4.8'
            assert tuple(map(str, text.tag_ranges('sel'))) == ('4.3','4.8')
            text.tag_remove('sel', '1.0', 'end')
            text.mark_set(anchor,'7.2')
            assert text.code_selection('4.3','7.2') == ('3.0','7.2')
            text.tag_add('sel','4.3','7.2')
            text.tag_remove('sel','7.2','end')
            app.update()
            assert tuple(map(str,text.tag_ranges('sel'))) == ('3.0','7.2')
            text.tag_remove('sel','1.0','end')
            text.mark_set('insert','7.0')
            press(text,'<BackSpace>')
            assert text.get('1.0','end-1c') == 'before\n\nafter'
            text.edit_undo()
            assert text.get('1.0','end-1c') == sample_code
            text.delete('1.0','end')
            text.insert('1.0','Sample')
            text.tag_add('sel','1.0','1.end')
            buttons[2].invoke()
            assert text.get('1.0','end-1c') == '<strong>Sample</strong>'
            assert 'hidden' in text.tag_names('1.1')
            text.tag_remove('sel','1.0','end')
            text.format_selection('右对齐')
            assert text.tag_ranges('align_right')
            text.delete('1.0','end')
            attachment = Path(temp) / '样例.zip'
            attachment.write_bytes(b'test')
            app.document_front = '---\ndownloadDir: /Download/test\n---\n'
            text.insert('1.0', '段落\n续行\n\n下一段')
            app.update()
            event = SimpleNamespace(x_root=text.winfo_rootx()+text.winfo_pixels(text.cget('padx'))+10,y_root=text.winfo_rooty()+18,
                                    data=app.tk.call('list',str(attachment)))
            assert text.drag_position(event) == COPY
            assert text.drop_files(event) == COPY
            text.render()
            assert len(text.photos) == 1
            assert text.get('1.0','end-1c').startswith('段落\n续行\n\n<a href="%')
            text.edit_separator()
            text.delete('4.0','4.end')
            assert '<a href=' not in text.get('1.0','end')
            text.edit_undo()
            text.render()
            original_link = text.get('1.0','end-1c')
            text.mark_set('insert','4.8')
            text.render()
            text.delete('4.8','4.9')
            assert text.get('1.0','end-1c') == original_link and text.photos
            app.mode_button.invoke()
            assert not text.photos
            app.mode_button.invoke()
            assert not text.tag_ranges('hidden')
            app.mode_button.invoke()
            assert text.photos and text.get('1.0','end-1c') == original_link
            pending_download = Path(temp)/'public/Download/test/样例.zip'
            assert not pending_download.exists()
            assert text.assets.downloads[pending_download].read_bytes() == b'test'
            text.edit_undo()
            assert text.get('1.0','end-1c') == '段落\n续行\n\n下一段'
            from PIL import Image
            pics = Path(temp) / 'public/Picture/test'
            pics.mkdir(parents=True)
            Image.new('RGB',(32,20)).save(pics/'1.png')
            Image.new('RGB',(24,16)).save(pics/'2.jpg')
            text.image_dir = '/Picture/test'
            sample = '<img src="1.png" />\n![](/Picture/test/2.jpg)\n<img src="missing.png" />'
            text.insert('1.0',sample)
            text.render()
            assert len(text.photos) == 3
            text.mark_set('insert','end-1c')
            for letter in 'abc':
                text.insert('insert',letter)
                assert len(text.photos) == 3
                assert 'hidden' in text.tag_names('1.5')
            text.delete('end-4c','end-1c')
            text.edit_separator()
            text.insert('end-1c', '\n\nplain')
            text.edit_separator()
            photo_names = tuple(text.image_names())
            text.insert('end-1c','word')
            assert tuple(text.image_names()) == photo_names
            assert text.get('1.0','end-1c').endswith('plainword')
            text.edit_undo()
            assert text.get('1.0','end-1c').endswith('plain')
            text.edit_redo()
            assert text.get('1.0','end-1c').endswith('plainword')
            text.edit_undo()
            text.edit_undo()
            photo_names = tuple(text.image_names())
            text.mark_set('insert', '2.0')
            text.tag_add('sel', '1.0', '2.end')
            app.update()
            assert tuple(text.image_names()) == photo_names
            assert 'hidden' in text.tag_names('1.5')
            text.tag_remove('sel', '1.0', 'end')
            assert sorted(photo.width() for _,photo in text.photos)[:2] == [24,32]
            assert text.get('1.0','end-1c').startswith(sample)
            text.edit_undo()
            text.insert('1.0','<!-- hidden -->')
            text.render()
            assert 'hidden' in text.tag_names('1.2')
            app.document_front = header
            text.delete('1.0','end')
            app.body_editor.insert('1.0', '# 测试\n<img />')
            assert app.save_body()
            assert read(app.document_path) == header + '# 测试\n<img />'
            app.edit_front()
            form = app.grab_current().winfo_children()[0]
            form.winfo_children()[2].winfo_children()[0].winfo_children()[0].winfo_children()[-1].insert(0, '修改')
            form.winfo_children()[1].winfo_children()[1].invoke()
            assert split_document(read(app.document_path))[0]['title'] == '修改'
            assert app.body_editor.get('1.0', 'end-1c') == '# 测试\n<img />'
            app.document_front = app.document_front.replace('---\n','---\nimageDir: /Picture/test\n',1)
            text.image_dir = '/Picture/test'
            text.delete('1.0','end')
            text.insert('1.0','### 答案\n\nflag')
            text.mark_set('insert','1.end')
            press(text,'<Return>')
            text.render()
            app.update()
            assert text.index('insert') == '3.0' and 'hidden' not in text.tag_names('insert')
            assert text.bbox('insert')[1] < text.bbox('5.0')[1]
            text.insert('insert','中文测试')
            app.update()
            assert text.get('1.0','end-1c') == '### 答案\n\n中文测试\n\nflag'
            box = text.bbox('insert')
            assert abs(int(text.tk.call('tk','caret',text._w,'-x')) - box[0]) <= 1
            assert int(text.tk.call('tk','caret',text._w,'-y')) == box[1]
            text.delete('1.0','end')
            text.insert('1.0','first\n\nsecond')
            text.mark_set('insert','3.0')
            press(text,'<BackSpace>')
            assert text.get('1.0','end-1c') == 'firstsecond'
            text.edit_undo()
            assert text.get('1.0','end-1c') == 'first\n\nsecond'
            text.delete('1.0','end')
            text.insert('1.0','first\n\nsecond')
            text.mark_set('insert','1.2')
            text.render()
            press(text,'<Down>')
            assert text.index('insert').startswith('3.'), text.index('insert')
            press(text,'<Up>')
            assert text.index('insert').startswith('1.')
            text.mark_set('insert','end-1c')
            press(text,'<Return>')
            from PIL import ImageGrab
            previous = ImageGrab.grabclipboard
            try:
                ImageGrab.grabclipboard = lambda: Image.new('RGB',(30,20))
                press(text,'<Control-v>')
            finally:
                ImageGrab.grabclipboard = previous
            assert '3.png' in text.get('1.0','end') and not (pics/'3.png').exists()
            assert app.save_body() and (pics/'3.png').exists()
            text.edit_undo()
            assert app.save_body() and not (pics/'3.png').exists()
            text.edit_redo()
            assert app.save_body() and (pics/'3.png').exists()
            assert '4.png' in text.assets.add(pics/'1.png')
            # Exercise a clipped image at the top of a scrolled, editable page.
            Image.new('RGB', (80, 640)).save(pics/'tall.png')
            text.delete('1.0', 'end')
            gallery = '<img src="tall.png" />\n\n' * 6
            body = gallery + '测试段落\n\n' + sample_code + '\n\n$x$\n\n' + '下一段\n\n'*30
            text.insert('1.0', body)
            text.mark_set('insert', '13.end')
            text.edit_reset()
            app.update()
            text.yview('13.0')
            text.yview_scroll(-min(120, text.winfo_height()//3), 'pixels')
            app.update()
            original_y = text.dlineinfo('13.0')[1]
            assert text.dlineinfo('11.0')[1] < 0
            names = tuple(text.image_names())
            press(text, '<Return>')
            assert text.index('insert') == '15.0'
            assert text.dlineinfo('13.0')[1] == original_y
            assert text.bbox('15.0') and text.bbox('15.0')[1] > text.bbox('13.0')[1]
            assert text.blocks == [(19, 21)] and text.code_rows == {20: 1}
            assert text.math_ranges[0][0] == '25.0'
            text.insert('insert', '中文')
            app.update()
            assert tuple(text.image_names()) == names
            assert text.dlineinfo('13.0')[1] == original_y
            text.edit_undo()
            text.edit_undo()
            app.update()
            assert text.get('1.0', 'end-1c') == body
            assert text.dlineinfo('13.0')[1] == original_y
            text.mark_set('insert', '18.end')
            text.see('insert')
            app.update()
            names = tuple(text.image_names())
            press(text, '<Return>')
            text.insert('insert', 'return 2')
            assert text.blocks == [(17, 20)] and text.code_rows == {18: 1, 19: 2}
            assert tuple(text.image_names()) == names
            assert text.get('19.0', '19.end') == 'return 2'
            text.delete('1.0', 'end')
            protected = '<div>\n内容\n</div>'
            text.insert('1.0', protected)
            text.insert('2.1', '不允许')
            assert text.get('1.0', 'end-1c') == protected
            sample = '# 总览\n\n'+fence+'python\n# 注释\n'+fence+'\n\n### 题目\n\n正文'
            text.delete('1.0', 'end')
            text.insert('1.0', sample)
            text.edit_modified(False)
            app.update()
            outline = text.outline
            assert outline.items == {1: (1, '总览'), 7: (3, '题目')}
            assert outline.canvas.cget('background') == text.cget('background') == BG
            width = text.winfo_width()
            outline.open()
            app.update()
            assert outline.expanded and text.winfo_width() == width
            outline.jump(7)
            app.update()
            assert outline.active == 7 and text.index('insert') == '7.4'
            assert not text.edit_modified() and text.get('1.0', 'end-1c') == sample
            outline.close()
            tick = chr(96)
            text.insert('end-1c', ' ' + tick + 'sum(x)' + tick)
            assert text.tag_ranges('inline_code') and app.writing.job is not None
            assert app.save_body()
            previous = app.document_original
            stamp = app.document_path.stat().st_mtime_ns
            text.insert('end-1c', ' 改动')
            app.writing.cancel()
            app.writing.autosave()
            history = app.writing.history
            assert history.read(history.pending()) == previous + ' 改动'
            assert app.document_original == read(app.document_path) == previous
            assert app.document_path.stat().st_mtime_ns == stamp and text.edit_modified()
            app.writing.restore_version(previous)
            assert text.edit_modified() and app.writing.reviewing
            assert app.writing.current_document() == previous
            assert read(app.document_path) == previous
            text.edit_undo()
            assert text.get('1.0','end-1c').endswith(' 改动')
            text.edit_modified(False)
            app.editor_switch.invoke()
            app.editor_switch.invoke()
            footer = app.grab_current().winfo_children()[0].winfo_children()[-1]
            next(b for b in footer.winfo_children() if b.cget('text') == '取消').invoke()
            assert app.page == 'categories'
            check_new_article(app, content, press)
        assert len(CATEGORIES) == 3
        for category in ('格式化文档', '批量处理数据'):
            app.choose_category(category)
            assert app.page == 'regions'
            assert len(REGIONS) == 4
            notices = []
            original_showinfo = messagebox.showinfo
            messagebox.showinfo = lambda *args, **kwargs: notices.append(args)
            try:
                for region in REGIONS[1:]:
                    app.choose_region(region)
                    assert app.page == 'regions' and app.region is None
                assert len(notices) == 3
            finally:
                messagebox.showinfo = original_showinfo
            app.choose_region('WP')
            assert app.page == 'workspace' and app.region == 'WP'
            assert tuple(app.task_buttons) == UI_TASKS[category]
            app.busy = True
            app.go_back()
            assert app.page == 'workspace'
            app.busy = False
            app.go_back()
            assert app.page == 'regions'
            app.go_back()
            assert app.page == 'categories'
        app.choose_category('修复文档')
        assert app.page == 'workspace' and app.region is None
        assert tuple(app.task_buttons) == UI_TASKS['修复文档']
        # Logs belong to their stage even when several stages arrive in one poll.
        app.task.set('修复 SVG')
        app.reset_workflow()
        app.events.put(('stage', ('准备', 0)))
        app.events.put(('text', 'prepare-only\n'))
        app.events.put(('stage', ('CTF / 修复 SVG', 0)))
        app.events.put(('text', 'svg-only\n'))
        app.events.put(('prompt', 'test prompt'))
        app.poll()
        assert app.steps[1]['state'] == '等待输入'
        assert 'svg-only' in app.log.get('1.0', 'end')
        assert 'prepare-only' not in app.log.get('1.0', 'end')
        app.select_step(0)
        assert 'prepare-only' in app.log.get('1.0', 'end')
        assert 'svg-only' not in app.log.get('1.0', 'end')
        app.begin_step('完成汇总', 1)
        assert app.selected_step == 0 and app.steps[1]['state'] == '有错误'
        app.finish_workflow('完成', 1)
        app.reset_workflow()
        app.begin_step('准备', 0)
        app.finish_workflow('已停止', 0)
        assert app.steps[0]['state'] == '已停止'
        assert app.steps[1]['state'] == '未执行'
        app.waiting_for_input = False
        # Reserve the input bar before allocating the remaining space to logs.
        app.geometry('760x500+10000+10000')
        app.deiconify()
        app.update()
        assert app.input.winfo_ismapped()
        assert app.input.winfo_rooty() >= app.winfo_rooty()
        assert app.input.winfo_rooty() + app.input.winfo_height() <= app.winfo_rooty() + app.winfo_height()
        # Exercise the same drop callback used by Explorer, including Tcl paths with spaces.
        import tempfile
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'public'
            child = root / '中文 空格'
            child.mkdir(parents=True)
            app.busy = True
            app.waiting_for_input = True
            app.directory_root = root
            outside = SimpleNamespace(data=app.tk.call('list', temporary))
            assert app.drop_directory(outside) == REFUSE_DROP
            assert app.waiting_for_input and app.answers.empty()
            accepted = SimpleNamespace(data=app.tk.call('list', str(child)))
            assert app.drop_directory(accepted) == COPY
            assert app.answers.get_nowait() == str(child.resolve())
            assert not app.waiting_for_input
            app.events.put(('prompt', AttachmentPrompt('测试回溯', child)))
            app.poll()
            app.update_idletasks()
            assert app.undo_button.winfo_ismapped()
            assert app.input.bindtags()[0] == 'EditorShortcut'
            press(app.input, '<Control-z>')
            app.update()
            assert app.answers.get_nowait() is BACK
            assert not app.undo_button.winfo_ismapped()
            files = (child / 'a.zip', child / 'b.zip')
            titles = ('甲', '乙')
            def picker_prompt(choices, candidate=None):
                app.events.put(('prompt', AttachmentPrompt('选择', child, files=files, titles=titles,
                                                           choices=choices, candidate=candidate)))
                app.poll()
                app.update()
            picker_prompt((), files[1])
            picker = app.picker
            assert str(picker.transient()) == str(app)
            assert picker.files.selection() == ('b.zip',)
            press(picker.files, '<Up>')
            press(picker.files, '<Return>')
            assert app.answers.get_nowait() == 'a.zip'
            picker_prompt((files[0],))
            assert picker.files.tag_has('used', 'a.zip')
            assert picker.files.selection() == ('b.zip',)
            assert 'a.zip' in picker.queue.get('1.0', '1.end')
            picker.queue.event_generate('<MouseWheel>', delta=-120)
            press(picker.files, '<Control-z>')
            assert app.answers.get_nowait() is BACK
            picker_prompt(())
            assert not picker.files.tag_has('used', 'a.zip')
            picker_prompt(files)
            press(picker.files, '<Return>')
            assert app.answers.get_nowait() == ''
            app.close_picker()
            app.busy = False
    except Exception:
        import tempfile
        import traceback
        report = traceback.format_exc()
        (Path(tempfile.gettempdir()) / 'Editor-gui-self-test.log').write_text(report, encoding='utf8')
        if sys.stderr:
            print(report, file=sys.stderr)
        raise SystemExit(1)
    finally:
        app.destroy()
