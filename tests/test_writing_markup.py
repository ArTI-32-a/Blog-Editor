import unittest

from writing_markup import (ITEM, Table, continue_item, expand, list_lines, statistics)


class MarkupTests(unittest.TestCase):
    def test_numbering_skips_fences(self):
        before = '### 008 标题\n~~~~text\n### 011 ignored\n~~~~\n\n'
        self.assertEqual(expand('### {n} {cursor}x', before), ('### 009 x', 8))
        self.assertEqual(expand('{n}. ', ''), ('01. ', 4))

    def test_stats_skip_code_and_metadata(self):
        source = ('## 短文\n<img src="1.jpg">\n![示意图](2.png)\n'
                  '<!-- <img src="1.jpg"> -->\n\n~~~\n<img src="3.jpg">\n~~~')
        self.assertEqual(statistics(source), '2 字   ·   2 张图片   ·   约 1 分钟')

    def test_structure(self):
        lines = ['a', '    b', '    c', 'd']
        numbered = list(list_lines(lines, '有序列表'))
        self.assertEqual(numbered, ['1. a', '    1. b', '    2. c', '2. d'])
        self.assertEqual(list(list_lines(numbered, '有序列表')), lines)
        self.assertEqual(continue_item(ITEM.match('   07) done')), '   08) ')
        self.assertEqual(continue_item(ITEM.match('  - [x] task')), '  - [ ] ')

    def test_preserve_cells(self):
        raw = ['outside', r'| [a](abc) | b\|c |', '| :--- | :----: |', r'| \$x | y |', 'outside']
        first, last, model = Table.at(raw, 2)
        self.assertEqual((first, last), (1, 3))
        self.assertEqual(model.rows, [['[a](abc)', 'b|c'], [r'\$x', 'y']])
        self.assertEqual(model.markdown(), '\n'.join(raw[1:4]))
        self.assertEqual(model.align, ['left', 'center'])
        self.assertIsNone(Table.at(['x | y', '|'], 0))
        self.assertIsNone(Table.at(['x | y', '| - |'], 1))

    def test_minimal_table(self):
        raw = ['a | b', '--- | ---', 'x | y']
        first, last, model = Table.at(raw, 0)
        self.assertEqual((first, last), (0, 2))
        self.assertEqual((model.widths, model.align), ([3,3], ['', '']))
        self.assertEqual(Table.at(model.markdown().splitlines(), 2)[2], model)
