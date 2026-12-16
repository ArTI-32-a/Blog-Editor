import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from article_pictures import Pictures
from document_history import History
from engine.core import Context


class Downloads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = Path(tmp.name).resolve()
        doc = project / 'src/content/test.md'
        doc.parent.mkdir(parents=True)
        self.front = '---\ndownloadDir: /Download/example\n---\n'
        doc.write_text(self.front, encoding='utf8', newline='')
        self.editor = SimpleNamespace(document_front=self.front, document_original=self.front,
            document_path=doc, document_context=Context(project, lambda *_: None, None))
        self.pics = Pictures(self.editor)
        self.addCleanup(self.pics.temp.cleanup)
        self.history = History(project, doc)
        self.file = project / '测试 #1.zip'
        self.target = project / 'public/Download/example' / self.file.name
        self.file.write_bytes(b'archive')
        self.link = self.pics.add_download(self.file)
        self.body = self.front + self.link

    def test_drop_undo_and_code_sample(self):
        self.assertFalse(self.target.parent.exists())
        sample = self.front + '~' * 3 + '\n' + self.link + '\n~~~\n' + chr(96) + self.link + chr(96)
        self.pics.save(sample)
        self.assertFalse(self.target.parent.exists())

    def test_draft_restores_snapshot_and_commits(self):
        self.file.unlink()
        self.history.checkpoint(self.body, 'draft', self.pics)
        self.history.checkpoint(self.body + ' new', 'draft', self.pics)
        self.assertFalse(self.target.parent.exists())
        self.pics.temp.cleanup()
        self.pics.downloads.clear()
        self.pics.downloads.update(self.history.restored_downloads(self.body, self.body, self.pics))
        self.pics.save(self.body)
        self.assertEqual(self.target.read_bytes(), b'archive')
        self.assertIn('%23', self.editor.document_path.read_text(encoding='utf8'))
        self.assertEqual(sum(not p.suffix for p in (self.history.root / 'downloads').iterdir()), 1)

    def test_conflict_never_overwrites(self):
        self.file.write_bytes(b'other')
        with self.assertRaises(ValueError):
            self.pics.add_download(self.file)
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b'different')
        with self.assertRaises(ValueError):
            self.pics.save(self.body)
        self.assertEqual(self.target.read_bytes(), b'different')

    def test_rollback_and_unsafe_directory(self):
        self.editor.document_context.write = lambda *args: self.fail_write()
        with self.assertRaises(OSError):
            self.pics.save(self.body)
        self.assertFalse(self.target.exists())
        self.editor.document_front = self.front.replace('example', '../escape')
        with self.assertRaises(ValueError):
            self.pics.add_download(self.file)

    @staticmethod
    def fail_write():
        raise OSError('模拟写入失败')
