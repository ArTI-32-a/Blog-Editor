"""Staged pictures and attachments. File numbers are reserved independently of undo."""
import filecmp
import html
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from uuid import uuid4

from PIL import Image
from bs4 import BeautifulSoup
from engine.core import split_document, read, contained_path


class Pictures:
    def __init__(self, editor):
        self.editor = editor
        self.public = editor.document_context.project / 'public'
        self.temp = tempfile.TemporaryDirectory(prefix='ArTI-images-')
        self.staged = {}
        self.downloads = {}

    def add_download(self, source):
        base = split_document(self.editor.document_front)[0].get('downloadDir')
        if not isinstance(base, str) or not base.strip().startswith('/Download/'):
            raise ValueError('本文需要有效的 downloadDir 才能插入附件')
        folder = self.public / unquote(base.strip()).lstrip('/')
        target = folder / source.name
        if not target.is_relative_to(self.public / 'Download') or target.resolve() != target:
            raise ValueError('附件路径无效')
        previous = self.downloads.get(target, target)
        if previous.exists():
            if not previous.is_file() or not filecmp.cmp(source, previous, shallow=False):
                raise ValueError('同名附件内容不同，请先重命名：' + source.name)
        else:
            temporary = Path(self.temp.name) / uuid4().hex
            shutil.copyfile(source, temporary)
            self.downloads[target] = temporary
        return f'<a href="{quote(source.name, safe="")}" download>文件</a>'


    def folder(self):
        base = self.editor.body_editor.image_dir
        if not base.startswith('/Picture/'):
            raise ValueError('请先在文章信息中设置 imageDir')
        folder = contained_path(self.public, unquote(base).lstrip('/'))
        if not folder.is_relative_to(self.public / 'Picture'):
            raise ValueError('图片目录无效')
        return folder

    def counter(self, folder, reserve=False):
        import hashlib
        key = hashlib.sha256(str(folder).casefold().encode()).hexdigest()
        record = self.public.parent / '_editor_backups' / 'image-numbers' / key
        record.parent.mkdir(parents=True, exist_ok=True)
        previous = int(record.read_text()) if record.exists() else 0
        numbers = [int(p.stem) for p in folder.glob('*') if p.stem.isdecimal()]
        number = max([previous, *numbers]) + int(reserve)
        tmp = record.with_suffix('.tmp')
        tmp.write_text(str(number))
        tmp.replace(record)
        return number

    def add(self, source):
        folder = self.folder()
        temporary = Path(self.temp.name) / uuid4().hex
        if isinstance(source, Path):
            shutil.copyfile(source, temporary)
            with Image.open(temporary) as image:
                image.verify()
            suffix = source.suffix.lower()
        else:
            source.save(temporary, format='PNG')
            suffix = '.png'
        target = folder / (str(self.counter(folder, True)) + suffix)
        self.staged[target] = temporary
        return f'<img src="{target.name}" alt="" style="max-width: 80%; height: auto;" />'

    def references(self, text, *, downloads=False):
        from body_editor import ASSETS, FENCE, mask_inline_code
        data, _, body = split_document(text)
        lines = []
        fence = None
        for line in body.splitlines():
            m = FENCE.match(line)
            if not fence and not m:
                lines.append(line)
            elif m:
                if not fence:
                    fence = m[1]
                elif m[1].startswith(fence) and not m[2].strip():
                    fence = None
        paths = set()
        for m in ASSETS.finditer(mask_inline_code('\n'.join(lines))):
            if downloads:
                if not re.match(r'<a\b', m[0], re.I):
                    continue
                anchor = BeautifulSoup(m[0], 'html.parser').a
                if not anchor or not anchor.has_attr('download'):
                    continue
                src = anchor.get('href', '')
            elif m['url']:
                src = m['url'].strip('<>')
            elif re.match(r'<img\b',m[0],re.I):
                src = BeautifulSoup(m[0],'html.parser').img.get('src','')
            else:
                continue
            url = urlsplit(src)
            if not url.path or url.scheme or url.netloc:
                continue
            name = unquote(url.path)
            if not name.startswith('/'):
                name = unquote(str(data.get('downloadDir' if downloads else 'imageDir','')).strip()) + '/' + name
            path = self.public / name.lstrip('/')
            if path.is_relative_to(self.public / ('Download' if downloads else 'Picture')) and path.resolve() == path:
                paths.add(path)
        return paths

    def changes(self, updated):
        wanted = self.references(updated)
        removed = self.references(self.editor.document_original) - wanted
        return wanted, {p for p in removed if p.is_file()}

    def save(self, updated, changes=None):
        editor = self.editor
        wanted, removed = changes if changes is not None else self.changes(updated)
        if removed:
            # Keep alternate references and shared assets, including legacy full URLs.
            for article in (self.public.parent/'src/content').rglob('*'):
                if article.suffix.lower() not in ('.md','.mdx') or not article.is_file():
                    continue
                source = updated if article == editor.document_path else read(article)
                decoded = unquote(html.unescape(source)).casefold()
                for p in tuple(removed):
                    directory = p.parent.relative_to(self.public).as_posix().casefold()
                    if directory in decoded and re.search(r'(?<![\w.-])' + re.escape(p.name.casefold()) + r'(?![\w.-])', decoded):
                        removed.discard(p)
        pending = {path: self.staged[path] for path in wanted & self.staged.keys()}
        if self.downloads:
            refs = self.references(updated, downloads=True)
            pending.update({path: self.downloads[path] for path in refs & self.downloads.keys()})

        def commit():
            if read(editor.document_path) != editor.document_original:
                raise ValueError('文档已被其他程序修改')
            editor.document_context.write(editor.document_path, updated)

        self.commit_assets(pending, removed, commit)

    def commit_assets(self, pending, removed, commit):
        """Commit the document last. A failed save rolls back only our own files."""
        editor = self.editor
        created, moved = [], {}
        try:
            for path, source in pending.items():
                if (path.resolve() != path or not any(path.is_relative_to(self.public / base)
                                                     for base in ('Picture', 'Download'))):
                    raise ValueError('资源路径已变更：' + path.name)
                if path.exists():
                    if not path.is_file() or not filecmp.cmp(source, path, shallow=False):
                        raise ValueError('资源文件冲突：' + path.name)
                    continue
                path.parent.mkdir(parents=True,exist_ok=True)
                with source.open('rb') as src, path.open('xb') as out:
                    created.append(path)
                    shutil.copyfileobj(src,out)
            for path in removed:
                self.counter(path.parent)
                backup = editor.document_context.backup_root / 'images' / uuid4().hex / path.name
                backup.parent.mkdir(parents=True,exist_ok=True)
                path.rename(backup)
                moved[path] = backup
            commit()
        except Exception:
            for path, backup in moved.items():
                backup.rename(path)
            for path in created:
                path.unlink()
            raise
        self.staged.update(moved)
