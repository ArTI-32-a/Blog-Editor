"""Source-only operations used by the local Markdown writing tools."""
from dataclasses import dataclass
import re

from body_editor import ASSETS, FENCE, mask_inline_code


TEMPLATES = {
    'ctf': '### {n} {cursor}\n\n#### 题目\n\n\n\n#### 答案\n\n\n\n#### 过程\n\n',
    'df': '### {n} {cursor}\n\n#### 题目\n\n\n\n#### 答案\n\n\n\n#### 分析过程\n\n',
    'crypto': ('### {n} {cursor}\n\n#### 题目\n\n\n\n#### 答案\n\n\n\n#### 过程\n\n\n\n'
               '#### 完整代码\n\n\x60\x60\x60python\n\n\x60\x60\x60\n\n'),
    '动态题目': '### {n} {cursor}\n\n#### 题目（动态）\n\n\n\n#### 答案\n\n\n\n#### 过程\n\n',
}

LISTS = {'无序列表': '- ', '有序列表': '1. ', '待办事项': '- [ ] '}
ITEM = re.compile(r'([ \t]*)([-+*]|[0-9]{1,9}[.)])([ \t]+)(?:\[([ xX])\]([ \t]+))?')
NUMBER = re.compile(r'^ {0,3}###[ \t]+([0-9]{1,9})(?=[ \t]|$)')
COMMAND = re.compile(r'[\w-]{1,40}')
WORDS = re.compile(r'[\u3400-\u9fff\uf900-\ufaff]|[A-Za-z0-9_]+|\w')
DIVIDER = re.compile(r':?-+:?')


def prose_lines(source):
    """Omit all fenced code, including Markdown examples inside larger fences."""
    fence = None
    for line in source.splitlines():
        match = FENCE.match(line)
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = None
        elif match:
            fence = match[1]
        else:
            yield line


def expand(template, before):
    previous = '00'
    if '{n}' in template:
        for line in prose_lines(before):
            number = NUMBER.match(line)
            if number:
                previous = number[1]
    number = str(int(previous) + 1).zfill(max(2, len(previous)))
    prefix, _, suffix = template.replace('{n}', number).partition('{cursor}')
    return prefix + suffix.replace('{cursor}', ''), len(prefix)


def statistics(source):
    prose = '\n'.join(prose_lines(source))
    masked = mask_inline_code(prose)
    images = 0
    chunks = []
    start = 0
    for asset in ASSETS.finditer(masked):
        chunks.append(prose[start:asset.start()])
        start = asset.end()
        if asset['url'] or re.match(r'<img\b', asset[0], re.I):
            images += 1
    chunks.append(prose[start:])
    visible = re.sub(r'\[([^\]\n]+)\]\([^\n)]*\)', r'\1', ' '.join(chunks))
    words = len(WORDS.findall(visible))
    return f'{words} 字   ·   {images} 张图片   ·   约 {(words + 399)//400} 分钟'


def continue_item(match):
    marker = match[2]
    if marker[0].isdigit():
        marker = str(int(marker[:-1]) + 1).zfill(len(marker)-1) + marker[-1]
    return match[1] + marker + ' ' + ('[ ] ' if match[4] else '')


def list_lines(lines, kind):
    markers = [ITEM.match(line) for line in lines]
    def same(m):
        if not m:
            return False
        return ('待办事项' if m[4] else '有序列表' if m[2][0].isdigit() else '无序列表') == kind

    remove = all(same(m) for m in markers)
    numbers = {}
    for line, match in zip(lines, markers):
        if len(lines) > 1 and not line.strip():
            yield line
            continue
        indent = line[:len(line)-len(line.lstrip(' \t'))]
        depth = len(indent.expandtabs(4))
        body = line[match.end():] if match else line[len(indent):]
        if remove:
            prefix = ''
        elif kind == '有序列表':
            numbers = {k: v for k, v in numbers.items() if k <= depth}
            numbers[depth] = numbers.get(depth, 0) + 1
            prefix = f'{numbers[depth]}. '
        elif kind == '待办事项' and same(match):
            prefix = f'- [{match[4]}] '
        else:
            prefix = LISTS[kind]
        yield indent + prefix + body


def cells(line):
    """Separate unescaped pipes and preserve escaped backslashes."""
    line = line.strip()
    if '|' not in line:
        return []
    result = []
    cell = []
    for token in re.findall(r'\\.|.', line):
        if token == '|':
            result.append(''.join(cell).strip())
            cell.clear()
        else:
            cell.append('|' if token == r'\|' else token)
    if not result:
        return []
    if line.startswith('|'):
        result.pop(0)
    if cell:
        result.append(''.join(cell).strip())
    return result


def quote_cell(value):
    # A single escaped bar already represents a literal bar in Markdown.
    return re.sub(r'\\.|[|]', lambda m: r'\|' if m[0] == '|' else m[0], value.strip())


@dataclass
class Table:
    rows: list
    widths: list
    align: list

    @classmethod
    def empty(cls):
        return cls([['列 1', '列 2', '列 3'], ['', '', ''], ['', '', '']], [14]*3, ['']*3)

    @classmethod
    def at(cls, lines, row):
        """Return zero-based inclusive bounds and data for the table containing row."""
        first = last = row
        while first > 0 and cells(lines[first-1]):
            first -= 1
        while last + 1 < len(lines) and cells(lines[last+1]):
            last += 1
        for separator in range(first + 1, last+1):
            rules = cells(lines[separator])
            if not rules or not all(DIVIDER.fullmatch(rule) for rule in rules):
                continue
            headings = cells(lines[separator-1])
            if len(headings) != len(rules) or row < separator-1:
                continue
            data = [headings]
            end = separator
            while end < last:
                values = cells(lines[end+1])
                if len(values) != len(rules):
                    break
                data.append(values)
                end += 1
            if end >= row:
                align = [('center' if rule.endswith(':') else 'left') if rule.startswith(':')
                         else ('right' if rule.endswith(':') else '') for rule in rules]
                return separator - 1, end, cls(data, [len(r.strip(':')) for r in rules], align)

    def markdown(self):
        def line(row):
            return '| ' + ' | '.join(row) + ' |'

        rules = [(':' if align in ('center', 'left') else '') + '-'*width
                 + (':' if align in ('center', 'right') else '')
                 for align, width in zip(self.align, self.widths)]
        lines = [line(quote_cell(value) for value in row) for row in self.rows]
        lines.insert(1, line(rules))
        return '\n'.join(lines)
