"""First-save and copy tests run against disposable blog trees."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from PIL import Image

from article_pictures import Pictures
from document_history import History
from document_save import (blank_document, destination, initial_fields, new_path,
                           pending_drafts, write_copy)
from engine.core import Context, read, split_document
from engine.formatting import document
from frontmatter_form import COLLECTION_FIELDS, validate
from shortcuts import DEFAULTS, load_keys


class DocumentSaves(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.root = self.project / 'src/content'
        for name in COLLECTION_FIELDS:
            (self.root / name).mkdir(parents=True)
        path = new_path(self.root, ())
        front = blank_document(path)
        self.body = '新文章'
        self.editor = e = SimpleNamespace(document_path=path, document_original=front, document_front=front,
            document_context=Context(self.project, lambda *_: None, None),
            desk=SimpleNamespace(root=self.root, pages={path: None}))
        e.body_editor = SimpleNamespace(image_dir=split_document(front)[0]['imageDir'])
        e.writing = SimpleNamespace(untitled=True, text=e.body_editor,
                                    current_document=lambda: e.document_front + self.body)
        self.assets = e.body_editor.assets = Pictures(e)
        self.addCleanup(self.assets.temp.cleanup)
        self.target = self.root / 'CTF/Crypto.md'
        self.data = initial_fields(self.root, self.target, {})

    def test_collection_rules(self):
        self.assertEqual(self.data['type'], 'Crypto')
        self.assertEqual(self.data['status'], 'draft')
        self.assertEqual(self.data['tags'], [])
        for folder, fields in COLLECTION_FIELDS.items():
            result = initial_fields(self.root, self.root / folder / 'other.md', {**self.data, 'custom': 42})
            self.assertEqual(result['custom'], 42)
            for key in ('imageDir', 'type', 'downloadDir'):
                self.assertEqual(key in result, key in fields)
        self.assertTrue(validate('startDate', None, 'Exp', 'draft', True))
        self.assertTrue(validate('pubDate', None, 'Exp', 'draft', True))
        self.assertTrue(validate('pubDate', None, 'CTF', 'published', True))
        self.assertFalse(validate('pubDate', None, 'CTF', 'draft', True))

    def test_no_phantom_article_and_recoverable_draft(self):
        first = self.editor.document_path
        history = History(self.project, first, untitled=True)
        history.checkpoint(self.editor.writing.current_document(), 'draft', self.assets)
        self.assertEqual(pending_drafts(self.root), {first})
        self.assertNotEqual(new_path(self.root, ()), first)
        self.assertFalse(first.parent.exists())
        history.dismiss()
        self.assertFalse(pending_drafts(self.root))

    def test_destination_limits(self):
        for bad in ('../outside.md', 'CTF/../DF/post.md', 'CTF/_hidden.md', 'CTF/test.txt',
                    'CTF/missing/sub.md', 'misc.md', 'unknown/test.md'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                destination(self.root, self.root / bad)

    def test_only_referenced_assets_committed_and_numbering_kept(self):
        picture = self.assets.add(Image.new('RGB', (12, 10)))
        self.assets.add(Image.new('RGB', (5, 5)))
        file = self.project / 'new file.zip'
        file.write_bytes(b'files')
        self.body += '\n' + picture + '\n' + self.assets.add_download(file)
        images = self.project / 'public/Picture/WpCTF/Crypto'
        images.mkdir(parents=True)
        (images / '13.jpg').write_bytes(b'keep')
        saved = write_copy(self.editor, self.target, None, self.data)
        self.assertEqual(saved, read(self.target))
        self.assertIn('src="14.png"', saved)
        self.assertNotIn('_editor_drafts', saved)
        self.assertEqual({x.name for x in images.iterdir()}, {'13.jpg', '14.png'})
        self.assertEqual((self.project / 'public/Download/WpCTF/Crypto/new file.zip').read_bytes(), b'files')

    def test_first_save_without_resource_fields(self):
        target = self.root / 'Knw/New File.md'
        fields = initial_fields(self.root, target, {'subject': 'notes'})
        self.body = self.assets.add(Image.new('RGB', (5, 5)))
        saved = write_copy(self.editor, target, None, fields)
        self.assertIn('/Picture/Knw/New%20File/', saved)
        self.assertNotIn('imageDir:', saved)
        self.assertTrue(next(iter(self.assets.references(saved))).exists())

    def test_conflict_rolls_back_assets(self):
        self.body = self.assets.add(Image.new('RGB', (12, 10)))
        self.target.write_text('externally changed', encoding='utf8')
        for expected in (None, 'old'):
            with self.assertRaises((ValueError, FileExistsError)):
                write_copy(self.editor, self.target, expected, self.data)
            self.assertEqual(read(self.target), 'externally changed')
            self.assertFalse(list((self.project / 'public').rglob('*.png')))
        self.editor.desk.pages[self.target] = None
        with self.assertRaises(ValueError):
            write_copy(self.editor, self.target, read(self.target), self.data)

    def test_confirmed_overwrite_preserves_outgoing_copy(self):
        self.target.write_bytes(b'previous')
        write_copy(self.editor, self.target, 'previous', self.data)
        history = History(self.project, self.target)
        self.assertEqual(history.read(history.entries()[0]), 'previous')
        self.assertEqual(split_document(read(self.target))[2], self.body)

    def test_save_as_new_collection_keeps_old_resources_and_relative_links(self):
        e = self.editor
        e.writing.untitled = False
        e.document_path = self.target
        e.desk.pages = {self.target: None}
        e.document_front = document(self.data, '', '')
        e.body_editor.image_dir = self.data['imageDir']
        image = self.assets.folder() / '1.png'
        image.parent.mkdir(parents=True)
        image.write_bytes(b'unchanged')
        e.document_original = e.document_front + '<img src="1.png" />'
        self.target.write_text(e.document_original, encoding='utf8', newline='')
        other = self.target.with_name('other article.md')
        other.touch()
        self.assets.add(Image.new('RGB', (6, 6)))
        self.body = '[other](other%20article.md#part)\n![](2.png)\n~~~\n[example](other%20article.md)\n~~~'
        dest = self.root / 'Knw/post.md'
        fields = initial_fields(self.root, dest, {**self.data, 'subject': 'new subject'})
        copy = write_copy(e, dest, None, fields)
        self.assertIn('[other](../CTF/other%20article.md#part)', copy)
        self.assertIn('[example](other%20article.md)', copy)
        self.assertIn('![](/Picture/WpCTF/Crypto/2.png)', copy)
        self.assertTrue((image.parent / '2.png').exists())
        self.assertEqual(image.read_bytes(), b'unchanged')
        self.assertEqual(read(self.target), e.document_original)

    def test_default_shortcuts_upgrade_remap_and_blacklist(self):
        before = {k: v for k, v in DEFAULTS.items() if k not in ('新建文章', '另存为')}
        self.assertEqual(load_keys({'shortcuts': before}, ()), DEFAULTS)
        self.assertEqual(DEFAULTS['新建文章'], 'Ctrl+N')
        self.assertEqual(DEFAULTS['另存为'], 'Ctrl+Shift+S')
        self.assertEqual(load_keys({'shortcuts': {'新建文章': 'F9'}}, ())['新建文章'], 'F9')
        values = load_keys({}, ('Ctrl+N', 'Ctrl+Shift+S'))
        self.assertEqual((values['新建文章'], values['另存为']), ('', ''))
