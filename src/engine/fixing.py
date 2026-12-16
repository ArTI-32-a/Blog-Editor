import re
from .core import read


def fix_svg(text):
    def replace(match):
        attrs = match[2]
        attr = r'\bpreserveAspectRatio\s*=\s*([\'"])(.*?)\1'
        if re.search(attr, attrs, re.S):
            attrs = re.sub(attr, 'preserveAspectRatio="xMinYMin slice"', attrs, count=1, flags=re.S)
        else:
            attrs = ' preserveAspectRatio="xMinYMin slice"' + attrs
        return '<' + match[1] + attrs + '>'
    return re.sub(r'<(svg|image)\b([^>]*)>', replace, text)


def single_to_double(text):
    """保留注释、双引号、模板及正则；仅改写普通单引号字符串。"""
    result, i, previous = [], 0, ''
    while i < len(text):
        ch = text[i]
        if text.startswith('//', i) or text.startswith('/*', i):
            line = text.startswith('//', i)
            end = text.find('\n' if line else '*/', i + 2)
            end = len(text) if end < 0 else end + (0 if line else 2)
            result.append(text[i:end])
            i = end
            continue
        if ch in "'\"`":
            end = i + 1
            while end < len(text):
                if text[end] == '\\':
                    end += 2
                elif text[end] == ch:
                    break
                else:
                    end += 1
            if end >= len(text):
                result.append(text[i:])
                break
            token = text[i:end+1]
            if ch == "'":
                inner, j = [], i + 1
                while j < end:
                    if text[j] == '\\' and j + 1 < end:
                        inner.append("'" if text[j+1] == "'" else text[j:j+2])
                        j += 2
                    else:
                        inner.append('\\"' if text[j] == '"' else text[j])
                        j += 1
                token = '"' + ''.join(inner) + '"'
            result.append(token)
            previous = ch
            i = end + 1
            continue
        regex_start = not previous or previous in '(,=:[!&|?{};+-*/%<>~^'
        if ch == '/' and regex_start:
            end, in_class = i + 1, False
            while end < len(text):
                if text[end] == '\\':
                    end += 2
                    continue
                if text[end] == '[':
                    in_class = True
                elif text[end] == ']':
                    in_class = False
                elif text[end] == '/' and not in_class:
                    end += 1
                    while end < len(text) and text[end].isascii() and text[end].isalpha():
                        end += 1
                    break
                elif text[end] == '\n':
                    break
                end += 1
            result.append(text[i:end])
            i, previous = end, '/'
            continue
        result.append(ch)
        if not ch.isspace():
            previous = ch
        i += 1
    return ''.join(result)


def walk_sources(directory, extensions):
    if not directory.exists():
        return []
    result = []
    for child in sorted(directory.iterdir()):
        if child.is_symlink() or child.name.startswith('_'):
            continue
        if child.is_dir():
            result.extend(walk_sources(child, extensions))
        elif child.suffix.lower() in extensions:
            result.append(child)
    return result


def svg_files(ctx):
    files = walk_sources(ctx.prepare, ('.svg',))
    ctx.each(files, lambda file: ctx.write(file, fix_svg(read(file))))


def quote_files(ctx):
    files = walk_sources(ctx.prepare, ('.ts', '.js', '.astro', '.mjs'))
    ctx.log('警告', '引号修复沿用旧版词法规则；复杂模板和 Astro 混合语法仍需人工检查差异。')
    ctx.each(files, lambda file: ctx.write(file, single_to_double(read(file))))
