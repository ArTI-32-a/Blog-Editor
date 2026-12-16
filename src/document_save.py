"""Untitled tabs, first save and Save As. No draft lives in src/content."""
import html
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from tkinter import filedialog, messagebox
from urllib.parse import quote, unquote, urlsplit

from article_checks import IMAGE, FILE, ATTR, REFERENCE, asset_dir, prose
from document_history import History
from engine.core import read, split_document
from engine.formatting import TYPES, document
from frontmatter_form import COLLECTION_FIELDS, review


def _slots(root):
    directory = root.parent.parent / '_editor_backups/untitled'
    if directory.resolve() != directory:
        return set()
    return {root / '_editor_drafts' / (p.name + '.md') for p in directory.glob('未命名 *')
            if re.fullmatch(r'未命名 [1-9]\d*', p.name) and p.is_dir() and p.resolve() == p}


def pending_drafts(root):
    return {p for p in _slots(root) if History(root.parent.parent, p, untitled=True).pending()}


def new_path(root, pages):
    # A virtual path keeps the link resolver and preview usable before first save.
    # It is never read, written, or added to the list of recent articles.
    reserved = _slots(root).union(pages)
    number = 1
    while True:
        path = root / '_editor_drafts' / f'未命名 {number}.md'
        if path not in reserved and not path.exists():
            return path
        number += 1


def blank_document(path):
    # These logical resource keys exist only in memory and in local checkpoints.
    return document({'imageDir': '/Picture/_editor_drafts/' + path.stem,
                     'downloadDir': '/Download/_editor_drafts/' + path.stem}, '', '')


def destination(root, path):
    if (not path.is_relative_to(root) or path.resolve() != path or not path.parent.is_dir()
            or path.suffix.lower() != '.md' or not path.stem.strip()
            or (path.exists() and not path.is_file())):
        raise ValueError('请选择 src/content 中的 Markdown 文件（.md）。')
    parts = path.relative_to(root).parts
    if len(parts) < 2 or parts[0] not in COLLECTION_FIELDS:
        raise ValueError('请在 src/content 的 CTF、DF、Exp 或 Knw 目录下保存文章。')
    if any(part.startswith('_') or getattr(os.path, 'isreserved', lambda _: False)(part) for part in parts):
        raise ValueError('名称不能以下划线开头，也不能使用系统保留名称。')
    return parts[0]


def suggested_dirs(root, target):
    collection, *parts = target.relative_to(root).with_suffix('').parts
    folder = 'Wp' + collection if collection in ('CTF', 'DF') else collection
    suffix = quote('/'.join([folder, *parts]), safe='/ -_.()')
    return {'imageDir': '/Picture/' + suffix, 'downloadDir': '/Download/' + suffix}


def initial_fields(root, target, old):
    collection = destination(root, target)
    fields = COLLECTION_FIELDS[collection]
    specific = {key for group in COLLECTION_FIELDS.values() for key in group}
    data = {k: v for k, v in old.items() if k not in specific or k in fields}
    data.setdefault('title', target.stem)
    data.setdefault('status', 'draft')
    data.setdefault('tags', [])
    if collection == 'CTF':
        kind = str(data['title']).split(' - ')[0]
        if kind == 'Pwn':
            kind = 'PWN'
        if kind in TYPES:
            data.setdefault('type', kind)
    for key, value in suggested_dirs(root, target).items():
        if key in fields:
            data.setdefault(key, value)
    return data


def _url_span(match):
    """Locate just the editable URL. Leave labels, quotes, titles and styles intact."""
    if match['url']:
        offset = int(match['url'].startswith('<') and match['url'].endswith('>'))
        return ('imageDir' if match['image'] else 'article',
                match.start('url') + offset, match.end('url') - offset)
    attrs = {m[1].lower(): m for m in ATTR.finditer(match['attrs'])}
    image = match['tag'].lower() == 'img'
    key = 'imageDir' if image else 'downloadDir' if 'download' in attrs else 'article'
    attr = attrs.get('src' if image else 'href')
    if attr and attr.lastindex > 1:
        start, end = attr.span(attr.lastindex)
        return key, match.start('attrs') + start, match.start('attrs') + end


def rebase_links(body, root, source, target, prefixes, renamed):
    """Rewrite local URLs only in prose. Examples in code or comments stay literal."""
    visible, _ = prose(body)
    lines = body.split('\n')
    for row, line in enumerate(visible.split('\n')):
        for match in reversed(list(REFERENCE.finditer(line))):
            span = _url_span(match)
            if not span:
                continue
            key, start, end = span
            url = line[start:end]
            if not url or url.startswith(('/', '#', '?')) or re.match(r'^[a-z][\w+.-]*:', url, re.I):
                continue
            name = urlsplit(url).path
            decoded = unquote(html.unescape(name))
            if key == 'article':
                if source.parent == target.parent:
                    continue
                file = Path(os.path.normpath(source.parent / decoded))
                if not file.is_relative_to(root) or not file.is_file():
                    continue
                value = quote(Path(os.path.relpath(file, target.parent)).as_posix(), safe='/')
            else:
                value = renamed.get((key, decoded), name)
                if key in prefixes:
                    value = quote(unquote(prefixes[key].rstrip('/')), safe='/') + '/' + value
            lines[row] = lines[row][:start] + value + lines[row][start+len(name):]
    return '\n'.join(lines)


def prepare_copy(editor, target, data):
    """Plan referenced staging files without consuming the source tab's assets."""
    session = editor.writing
    root = editor.desk.root
    source = session.current_document()
    old, front, body = split_document(source)
    assets = session.text.assets
    pending, prefixes, renamed = {}, {}, {}
    defaults = suggested_dirs(root, target)
    for key, kind, files in (('imageDir', IMAGE, assets.staged), ('downloadDir', FILE, assets.downloads)):
        refs = assets.references(source, downloads=kind == FILE) & files.keys() if files else set()
        if not session.untitled:
            if old.get(key) and old[key] != data.get(key):
                prefixes[key] = old[key]
            pending.update({path: files[path] for path in refs})
        elif refs:
            folder = asset_dir(root.parent.parent, {**defaults, **data}, kind)
            if key not in data:
                prefixes[key] = defaults[key]
            # A destination chosen on first save might already have numbered pictures.
            if kind == IMAGE:
                last = assets.counter(folder)
                for path in sorted(refs, key=lambda p: int(p.stem)):
                    last = max(last + 1, int(path.stem))
                    name = str(last) + path.suffix
                    renamed[key, path.name] = name
                    pending[folder / name] = files[path]
            else:
                pending.update({folder / path.name: files[path] for path in refs})
    body = rebase_links(body, root, editor.document_path, target, prefixes, renamed)
    updated = front + body if not session.untitled and data == old else document(data, body, source)
    if pending:
        links = assets.references(updated) | assets.references(updated, downloads=True)
        if not pending.keys() <= links:
            raise ValueError('有暂存资源的链接无法迁移，请检查图片或附件地址。')
    return updated, pending


def _create(target, updated):
    """Publish complete UTF-8 bytes without overwriting a racing file creation."""
    out = NamedTemporaryFile(dir=target.parent, prefix='._editor_', delete=False)
    temp = Path(out.name)
    try:
        with out:
            out.write(updated.encode('utf8'))
        if os.name == 'nt':
            temp.rename(target)  # Windows rename fails if target already exists.
        else:
            os.link(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def write_copy(editor, target, expected, data):
    """Never apply source-document deletions to a copy. Recheck after the modal form."""
    root = editor.desk.root
    destination(root, target)
    if target in editor.desk.pages:
        raise ValueError('这个文件已在标签页中打开，请选择其他文件名。')
    updated, pending = prepare_copy(editor, target, data)

    def write():
        destination(root, target)
        if expected is None:
            _create(target, updated)
        else:
            if read(target) != expected:
                raise ValueError('目标文件已在外部修改，请重新选择。')
            History(root.parent.parent, target).record(expected, 'save')
            editor.document_context.write(target, updated)

    editor.body_editor.assets.commit_assets(pending, (), write)
    return updated


def save_as(editor):
    """Keep the operation synchronous for the 'Save before closing?' flow."""
    session = editor.writing
    root = editor.desk.root
    current = editor.document_path
    session.cancel()
    try:
        choice = filedialog.asksaveasfilename(
            parent=editor, title='保存新文章' if session.untitled else '另存为',
            initialdir=str(root if session.untitled else current.parent),
            initialfile='' if session.untitled else current.stem + ' - 副本.md',
            defaultextension='.md', filetypes=[('Markdown 文章', '*.md')])
        if not choice:
            return False
        target = Path(choice)
        if target == current and not session.untitled:
            return editor.save_body()
        old = {} if session.untitled else split_document(editor.document_front)[0]
        fields = initial_fields(root, target, old)
        if not session.untitled and current.relative_to(root).parts[0] == target.relative_to(root).parts[0]:
            fields = {**old, **fields}
        if target in editor.desk.pages:
            raise ValueError('这个文件已在其他标签页中打开，请选择其他文件名。')
        # The native Save As dialog has already asked for overwrite confirmation.
        expected = read(target) if target.exists() else None
        saved = None

        def commit(data):
            nonlocal saved
            if editor.writing is not session:
                raise ValueError('当前文章已切换，请重新保存。')
            saved = write_copy(editor, target, expected, data)

        window = review(editor, editor, root, target, initial=fields, on_save=commit)
        editor.wait_window(window)
        if saved is None:
            return False
        if session.wrote_draft:
            try:
                session.history.dismiss()
            except (ValueError, OSError):
                pass  # Retain the old checkpoint when it cannot be marked as saved.
        if session.untitled and (session.text.assets.staged or session.text.assets.downloads):
            # Old undo positions refer to virtual names that no longer exist.
            session.text.edit_reset()
            session.text.assets.staged.clear()
            session.text.assets.downloads.clear()
        editor.desk.retarget(target)
        session.text.edit_separator()
        session.text.clear_photos()
        editor.load_body(target, original=saved)
        editor.desk.label()
        editor.desk.track()
        editor.refresh_directory_tree()
        return True
    except (ValueError, OSError) as error:
        messagebox.showerror('无法保存文章', str(error), parent=editor)
        return False
    finally:
        if session.text.edit_modified():
            session.changed()
        session.text.focus_set()
