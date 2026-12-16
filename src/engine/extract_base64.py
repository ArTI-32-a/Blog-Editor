"""提取 HTML / Markdown 中的 Base64 data URL，统一输出下载链接。"""
import base64
import html
import mimetypes
from pathlib import Path
import re
from urllib.parse import quote, unquote

from .core import contained_path, read, split_document


def references(text):
    found = []
    # 先匹配有闭合标签的容器，避免只替换开标签而留下 </object> 等残片。
    pattern = r'<(?P<tag>a|object|iframe)\b[^>]*>.*?</(?P=tag)\s*>|<[A-Za-z][^>]*>'
    for tag in re.finditer(pattern, text, re.I | re.S):
        opening = tag[0].split('>', 1)[0] + '>'
        name = re.search(r'(?<![\w:-])download\s*=\s*([\'"])(.*?)\1', opening, re.I | re.S)
        for attr in re.finditer(r'(?<![\w:-])(href|src|data)\s*=\s*([\'"])(.*?)\2', opening, re.I | re.S):
            url = html.unescape(attr[3])
            if url.lower().startswith('data:') and ';base64,' in url.lower():
                found.append((tag.start(), tag.end(), url,
                              html.unescape(name[2]) if name and attr[1].lower() == 'href' else '',
                              tag[0], bool(re.match(r'<a\b', opening, re.I)), ''))
                break
    for match in re.finditer(r'!?\\*\[[^\]\r\n]*\\*\]\\*\((data:[^)]*;base64,[^)]*)\\*\)', text, re.I):
        if not any(start <= match.start(1) < end for start, end, *_ in found):
            label = re.search(r'\[([^\]]*)\]', match[0])[1].rstrip('\\')
            found.append((match.start(), match.end(), match[1].rstrip('\\').strip(), '', match[0], False, label))
    return sorted(found)


def download_link(original, href, anchor, label):
    escaped = html.escape(href, quote=True)
    if anchor:
        opening, rest = original.split('>', 1)
        opening = re.sub(r'(?<![\w:-])href\s*=\s*([\'"])(.*?)\1',
                         lambda _: f'href="{escaped}"', opening, count=1, flags=re.I | re.S)
        if not re.search(r'\sdownload(?=\s|=|/|$)', opening, re.I):
            opening += ' download'
        return opening + '>' + rest
    return f'<a href="{escaped}" download>{html.escape(label or "文件")}</a>'


def decode(url, suggested):
    header, encoded = url.split(',', 1)
    fields = header[5:].split(';')
    mime = fields[0].lower()
    if fields[-1].lower() != 'base64':
        raise ValueError('无效 Base64 data URL')
    data = base64.b64decode(re.sub(r'\s+', '', unquote(encoded)), validate=True)
    if not suggested:
        for field in fields[1:-1]:
            if '=' in field and field.split('=', 1)[0].lower() in ('name', 'filename'):
                suggested = unquote(field.split('=', 1)[1]).strip('"\'')
                break
    # 文件名仅保留最后一级，并去掉 Windows 不允许的字符和保留名。
    name = Path(suggested.replace('\\', '/')).name if suggested else ''
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .')
    if re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', name, re.I):
        name = '_' + name
    extension = {'image/jpeg': '.jpg', 'image/svg+xml': '.svg',
                 'application/octet-stream': '.bin'}.get(mime) or mimetypes.guess_extension(mime) or '.bin'
    if not re.fullmatch(r'\.[A-Za-z0-9]+', extension):
        extension = '.bin'
    if name and not Path(name).suffix:
        name += extension
    return data, name, extension


def extract(ctx, article):
    original = read(article)
    _, front, body = split_document(original)
    found = references(body)
    if not found:
        ctx.log('跳过', '未发现 HTML / Markdown 中的 Base64 文件引用')
        return
    ctx.log('信息', f'发现 {len(found)} 处 Base64 文件引用')
    public = ctx.project / 'public'
    directory = ctx.ask_directory('文件输出目录：public/ 下的相对路径；输入 . 表示 public 本身；回车跳过本文', public)
    if directory is None:
        return
    replacements, saved = [], {}
    for start, end, url, suggested, original_link, anchor, label in found:
        ctx.check()
        try:
            data, name, extension = decode(url, suggested)
        except (ValueError, TypeError) as error:
            ctx.errors += 1
            ctx.log('错误', f'Base64 文件解码失败，保留原引用：{error}')
            continue
        key = (data, name, extension)
        if key not in saved:
            name = name or f'{len(saved) + 1}{extension}'
            destination = contained_path(directory, name)
            number = 2
            while destination.exists() and (not destination.is_file() or destination.read_bytes() != data):
                destination = contained_path(directory, f'{Path(name).stem}_{number}{Path(name).suffix}')
                number += 1
            ctx.write(destination, data)
            saved[key] = '/' + '/'.join(quote(part, safe='') for part in destination.relative_to(public).parts)
        href = saved[key]
        replacements.append((start, end, download_link(original_link, href, anchor, label)))
    for start, end, value in reversed(replacements):
        body = body[:start] + value + body[end:]
    if replacements:
        ctx.write(article, front + body)
    ctx.log('信息', f'已提取 {len(saved)} 个文件，更新 {len(replacements)} 处引用')
