import base64
import datetime as dt
import html
import mimetypes
from pathlib import Path
import re
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen
import yaml
from .core import AttachmentPrompt, BACK, Cancelled, contained_path, read, split_document

TYPES = ('Misc', 'Crypto', 'Reverse', 'Web', 'PWN', 'Digit Safety', 'Osint')
CTF_TITLE = re.compile(r'(?:Reverse|Misc|Crypto|Pwn|PWN|Web|Digit Safety|Osint|\d+\.\d+\s+.+)(?: - [A-Za-z0-9]+)?')
DF_TITLE = re.compile(r'\d+ - [a-zA-Z\u4e00-\u9fa5_]+(?: - [a-zA-Z\u4e00-\u9fa5_]+)?')


def clean_details(text):
    def replace(match):
        inner = re.sub(r'<br\s*/?>', '\n', match[1], flags=re.I)
        inner = re.sub(r'</p>\s*<p[^>]*>', '\n', inner, flags=re.I)
        inner = re.sub(r'<[^>]*>', lambda m: '\n' + m[0] + '\n' if re.match(r'<img\b', m[0], re.I) else '', inner)
        return re.sub(r'\n{3,}', '\n\n', inner)
    return re.sub(r'<details[^>]*>(.*?)</details>', replace, text, flags=re.I | re.S)


def clean_fonts(text):
    text = re.sub(r'<font\b[^>]*>', lambda m: re.sub(r'\s+style="[^"]*color[^"]*"', '', m[0], flags=re.I), text, flags=re.I)
    return re.sub(r'<font\s*>(.*?)</font>', r'\1', text, flags=re.I | re.S)


def valid_date(value):
    if isinstance(value, dt.date):
        return value.date() if isinstance(value, dt.datetime) else value
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}[-.]\d{2}[-.]\d{2}', value.strip()):
        return None
    try:
        return dt.date.fromisoformat(value.strip().replace('.', '-'))
    except ValueError:
        return None


def select_option(value, options):
    if value.isascii() and value.isdigit():
        index = int(value) - 1
        return options[index] if 0 <= index < len(options) else None
    if len(value) == 1 and 'a' <= value.lower() <= 'z':
        index = ord(value.lower()) - 97
        if index < len(options):
            return options[index]
    return next((x for x in options if x.lower() == value.lower()), None)


def prompt_valid(ctx, prompt, parser):
    while True:
        value = parser(ctx.ask(prompt))
        if value is not None:
            return value
        ctx.log('警告', '格式不符，请重新输入。')


def document(data, body, original):
    newline = '\r\n' if '\r\n' in original else '\n'
    front = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100000).replace('\n', newline)
    return '---' + newline + front + '---' + newline + body


def attachment_files(directory):
    entries = list(directory.iterdir())
    if any(entry.is_dir() for entry in entries):
        raise ValueError('附件目录含有子目录，请重新选择')
    files = sorted((p for p in entries if p.is_file() and not p.is_symlink()), key=lambda p: p.name.casefold())
    if not files:
        raise ValueError('附件目录中没有文件，请重新选择')
    return files


def asset_directory(ctx, data, key, collection, needed=True, reselect=False):
    kind = 'Picture' if key == 'imageDir' else 'Download'
    public = ctx.project / 'public'
    root = public / kind / ('Wp' + collection)
    existing = data.get(key) if not reselect else None
    while True:
        try:
            if existing:
                value, existing = existing, None
                if not isinstance(value, str) or not value.startswith('/' + kind + '/'):
                    raise ValueError(f'{key} 路径无效')
                directory = contained_path(root, str(public / unquote(value.lstrip('/'))))
            else:
                directory = ctx.ask_directory(f'{key}：{root.relative_to(public)} 下的目录（必填）', root)
                if directory is None:
                    ctx.log('提示', f'{key} 必填，请选择目录')
                    continue
            if needed and key == 'downloadDir':
                attachment_files(directory)
            if needed and key == 'imageDir' and directory.exists() and any(directory.iterdir()):
                raise ValueError('图片目录非空，请重新选择空目录')
            data[key] = '/' + directory.relative_to(public).as_posix()
            return directory
        except (OSError, ValueError) as error:
            ctx.log('提示', str(error))


def preserve_asset_links(body, key, old, new):
    if not isinstance(old, str) or not old.startswith(('/Picture/', '/Download/')) or old == new:
        return body
    tag, attr = ('img', 'src') if key == 'imageDir' else ('a', 'href')
    _, fences = markdown_headings(body)
    def expand(match):
        opening = match[0]
        if any(start <= match.start() < end for start, end in fences):
            return opening
        if tag == 'a' and not re.search(r'\sdownload(?=[\s=>])', opening, re.I):
            return opening
        def absolute(value):
            url = value[3]
            if not url or url.startswith(('/', '#', '?')) or urlsplit(url).scheme:
                return value[0]
            return value[1] + value[2] + html.escape(old.rstrip('/'), quote=True) + '/' + url + value[2]
        return re.sub(r'(\s' + attr + r'\s*=\s*)(["\'])(.*?)\2', absolute, opening, flags=re.I | re.S)
    return re.sub(r'<' + tag + r'\b[^>]*>', expand, body, flags=re.I)


def prepare_directories(ctx, file, collection, options, full=False, metadata_data=None):
    original = read(file)
    data, _, body = split_document(original)
    before = data.copy()
    if metadata_data is not None:
        data = metadata_data
    needed = {'imageDir': 'images' in options and bool(find_images(body))}
    if collection == 'CTF':
        needed['downloadDir'] = 'downloads' in options and bool(question_positions(body))
    for key, active in needed.items():
        if not full and not active:
            continue
        directory = asset_directory(ctx, data, key, collection, active)
        body = preserve_asset_links(body, key, before.get(key), data.get(key))
        ctx.asset_dirs[file, key] = directory
    if data != before:
        ctx.write(file, document(data, body, original))


def metadata(ctx, file, collection, options=None):
    text = read(file)
    data, _, body = split_document(text)
    rule = CTF_TITLE if collection == 'CTF' else DF_TITLE
    if not isinstance(data.get('title'), str) or not rule.fullmatch(data['title']):
        hint = 'Reverse / Misc / Crypto / Pwn / PWN / Web / Digit Safety / Osint（可加 - Week1 等后缀）' if collection == 'CTF' else '数字 - 名字[ - 名字]'
        data['title'] = prompt_valid(ctx, 'title：' + hint, lambda v: v if rule.fullmatch(v) else None)
    if data.get('status') not in ('draft', 'published'):
        data['status'] = prompt_valid(ctx, 'status：1/a=draft，2/b=published', lambda v: select_option(v, ('draft', 'published')))
    date = valid_date(data.get('pubDate'))
    if date is None:
        date = dt.date.today()
        ctx.log('信息', f'pubDate 自动使用本地日期：{date.isoformat()}')
    data['pubDate'] = date
    if collection == 'CTF' and data.get('type') not in TYPES:
        data['type'] = prompt_valid(ctx, 'type：' + '，'.join(f'{i+1}/{chr(97+i)}={v}' for i, v in enumerate(TYPES)), lambda v: select_option(v, TYPES))
    if not isinstance(data.get('tags'), list) or not all(isinstance(v, str) for v in data['tags']):
        # 连字符是标签的一部分，不是分隔符。
        while True:
            value = ctx.ask('tags（必填）：逗号分隔，无标签请输入 []')
            tags = [tag.strip() for tag in re.split(r'[,，.·\\/;；]+', value) if tag.strip()]
            if tags:
                data['tags'] = [] if value == '[]' else tags
                break
            ctx.log('提示', '请填写标签或明确输入 []')
    if options is None:
        ctx.write(file, document(data, body, text))
    else:
        prepare_directories(ctx, file, collection, options, full=True, metadata_data=data)


def find_images(text):
    patterns = (
        r'!\\*\[([^\]\r\n]*?)\\*\]\\*\(\s*\[[^\]\r\n]*\]\((https?://[^)\s]+)\)\s*\\*\)',
        r'!\\*\[([^\]\r\n]*?)\\*\]\\*\((https?://[^)\r\n]+|data:image/[^)\r\n]+)\)',
    )
    found, occupied = [], []
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            if any(a <= match.start() < b for a, b in occupied):
                continue
            found.append((match[0], match[2].rstrip('\\'), match[1], True, match.start()))
            occupied.append(match.span())
    for match in re.finditer(r'<img\b[^>]*>', text, re.I):
        src = re.search(r'\bsrc\s*=\s*([\'"])(.*?)\1', match[0], re.S | re.I)
        if not src or not re.match(r'https?://|data:image/', html.unescape(src[2])):
            continue
        alt = re.search(r'\balt\s*=\s*([\'"])(.*?)\1', match[0], re.S | re.I)
        found.append((match[0], html.unescape(src[2]), html.unescape(alt[2]) if alt else '', False, match.start()))
    # 相同源地址只下载一次；各个引用的 alt / HTML 属性仍分别处理。
    return sorted(found, key=lambda x: x[4])


def download_image(src):
    if src.startswith('data:'):
        header, encoded = src.split(',', 1)
        if ';base64' not in header:
            raise ValueError('仅支持 base64 图片 data URL')
        mime = header[5:].split(';')[0]
        data = base64.b64decode(encoded, validate=True)
    else:
        request = Request(src, headers={'User-Agent': 'Mozilla/5.0 ArTIEditor'})
        with urlopen(request, timeout=30) as response:
            mime = response.headers.get_content_type()
            data = response.read()
    extension = {'image/jpeg': '.jpg', 'image/svg+xml': '.svg'}.get(mime) or mimetypes.guess_extension(mime)
    if not extension:
        extension = Path(urlsplit(src).path).suffix or '.png'
    if not re.fullmatch(r'\.[A-Za-z0-9]+', extension):
        raise ValueError('无效图片扩展名')
    return data, extension


def image_html(full, href, alt, markdown):
    href = html.escape(href, quote=True)
    if markdown:
        return f'<img src="{href}" alt="{html.escape(alt, quote=True)}" style="max-width: 80%; height: auto;" />'
    result = re.sub(r'(\bsrc\s*=\s*)([\'"])(.*?)\2', lambda m: m[1] + '"' + href + '"', full, count=1, flags=re.S | re.I)
    def style(match):
        remaining = re.sub(r'(?:^|;)\s*(?:max-width|height)\s*:[^;]*', '', match[2], flags=re.I).strip().rstrip(';')
        return f'style={match[1]}' + (remaining + '; ' if remaining else '') + f'max-width: 80%; height: auto;{match[1]}'
    if re.search(r'\bstyle\s*=', result, re.I):
        result = re.sub(r'\bstyle\s*=\s*([\'"])(.*?)\1', style, result, count=1, flags=re.S | re.I)
    else:
        result = re.sub(r'\s*(/?>)$', r' style="max-width: 80%; height: auto;"\1', result)
    return re.sub(r'\s*/?>$', ' />', result)


def images(ctx, file):
    original = read(file)
    _, front, body = split_document(original)
    found = find_images(body)
    if not found:
        ctx.log('跳过', '未发现待提取的远程或内嵌图片')
        return
    ctx.log('信息', f'发现 {len(found)} 处图片引用')
    if (file, 'imageDir') not in ctx.asset_dirs:
        prepare_directories(ctx, file, ctx.collection, ('images',))
        _, front, body = split_document(read(file))
    directory = ctx.asset_dirs.pop((file, 'imageDir'))
    if directory is None:
        return
    if directory.exists() and any(directory.iterdir()):
        raise ValueError('图片目录已非空，请重新选择')
    downloaded = {}
    for full, src, alt, is_md, _ in found:
        ctx.check()
        if src not in downloaded:
            try:
                buffer, extension = download_image(src)
                number = len(downloaded) + 1
                destination = directory / f'{number}{extension}'
                while destination.exists():
                    number += 1
                    destination = directory / f'{number}{extension}'
                ctx.write(destination, buffer)
                downloaded[src] = destination.name
            except Cancelled:
                raise
            except Exception as error:
                ctx.errors += 1
                ctx.log('错误', f'图片下载失败，保留原引用：{src[:100]} · {error}')
                continue
        body = body.replace(full, image_html(full, downloaded[src], alt, is_md))
    ctx.write(file, front + body)


def markdown_headings(text):
    """保留字符偏移，排除 frontmatter、注释和围栏代码中的伪标题。"""
    _, front, _ = split_document(text)
    masked = re.sub(r'<!--.*?-->', lambda m: re.sub(r'[^\r\n]', ' ', m[0]), text, flags=re.S)
    fence, length, offset = None, 0, 0
    result, code_ranges = [], []
    code_start = None
    for line in masked.splitlines(keepends=True):
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)', line.rstrip('\r\n'))
        if offset < len(front):
            pass
        elif marker:
            if fence is None:
                fence, length, code_start = marker[1][0], len(marker[1]), offset
            elif marker[1][0] == fence and len(marker[1]) >= length and not marker[2].strip():
                code_ranges.append((code_start, offset + len(line)))
                fence, code_start = None, None
        elif fence is None:
            value = re.sub(r'^\*\*(.*?)\*\*$', r'\1', line.strip())
            match = re.fullmatch(r'(#{1,6})\s+(.+?)\s*#*\s*', value)
            if match is None:
                match = re.fullmatch(r'(#{1,6})[^\S\r\n]*(题目.*)', value)
            if match:
                result.append((offset, offset + len(line), len(match[1]), match[2]))
        offset += len(line)
    if code_start is not None:
        code_ranges.append((code_start, len(text)))
    return result, code_ranges


def download_sections(text):
    headings, _ = markdown_headings(text)
    sections = []
    for index, (start, content_start, depth, label) in enumerate(headings):
        if not label.startswith('题目'):
            continue
        following = headings[index + 1:]
        end = next((h[0] for h in following if h[2] <= depth), len(text))
        problem_end = next((h[0] for h in following if h[2] < depth or (h[2] == depth and h[3].startswith('题目'))), len(text))
        title = next((h[3] for h in reversed(headings[:index]) if h[2] < depth), '未命名题目')
        sections.append((content_start, end, problem_end, title))
    return sections


def question_positions(text):
    return [(end, title) for _, end, _, title in download_sections(text)]


def letters(index):
    result = ''
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        result = chr(97 + rem) + result
    return result


def match_attachment_titles(candidates, name):
    exact = [path for path, title in candidates if title == name]
    if exact:
        return exact
    folded = name.casefold()
    same_casefold = [path for path, title in candidates if title.casefold() == folded]
    if same_casefold:
        return same_casefold
    suffix = re.compile(r'\s*[(（][0-9]+[)）]\Z')
    numbered = [path for path, title in candidates if suffix.sub('', title).casefold() == folded]
    if numbered:
        return numbered
    title_pattern = '[ _]'.join(re.escape(part) for part in folded.split(' '))
    with_underscores = re.compile(title_pattern + r'(?:[\s_]*[(（][0-9]+[)）])?')
    return [path for path, title in candidates if with_underscores.fullmatch(title.casefold())]


def matching_attachments(files, name):
    direct = match_attachment_titles([(path, path.stem) for path in files], name)
    if direct:
        return direct
    wrapped = []
    for path in files:
        match = re.fullmatch(r'attachments?[(（](.+)[)）]', path.stem, re.IGNORECASE)
        if match:
            wrapped.append((path, match[1]))
    wrapped_matches = match_attachment_titles(wrapped, name)
    if wrapped_matches:
        return wrapped_matches

    prefixed = []
    for path in files:
        stem = path.stem
        for separator in re.finditer(r'(?<!-)-(?!-)| +', stem):
            if stem[:separator.start()].strip():
                prefixed.append((path, stem[separator.end():]))
    return list(dict.fromkeys(match_attachment_titles(prefixed, name)))


def downloads(ctx, file):
    original = read(file)
    positions = question_positions(original)
    if not positions:
        ctx.log('跳过', '没有找到题目标题')
        return
    if (file, 'downloadDir') not in ctx.asset_dirs:
        prepare_directories(ctx, file, ctx.collection, ('downloads',))
    directory = ctx.asset_dirs.pop((file, 'downloadDir'))
    while directory is not None:
        original = read(file)
        positions = question_positions(original)
        files = attachment_files(directory)
        for index, attachment in enumerate(files):
            ctx.log('选项', f'{index+1}/{letters(index)} · {attachment.name}')
        titles = [title for _, title in positions]
        choices = []
        while True:
            candidate = None
            index = len(choices)
            if index == len(positions):
                message = '本篇附件已选完，回车确认写入，或回溯修改最后一题'
            else:
                title = positions[index][1]
                name = re.sub(r'^\d+\s*', '', title.strip()) or title.strip()
                matches = matching_attachments([p for p in files if p not in choices], name)
                hint = '数字 / 字母 / 文件名；回车跳过'
                if len(matches) == 1:
                    candidate = matches[0]
                    hint = f'匹配到 {candidate.name}，回车确认；也可另选附件，或输入 / 跳过'
                message = f'{index+1}/{len(positions)} · {title}：{hint}'
            prompt = AttachmentPrompt(message, directory if index < len(positions) else None,
                                      files=files, titles=titles, choices=choices, candidate=candidate)
            answer = ctx.ask(prompt)
            if answer is BACK:
                if not choices:
                    data, _, body = split_document(original)
                    old = data.get('downloadDir')
                    directory = asset_directory(ctx, data, 'downloadDir', ctx.collection, reselect=True)
                    if directory:
                        body = preserve_asset_links(body, "downloadDir", old, data["downloadDir"])
                        ctx.write(file, document(data, body, original))
                    break
                choices.pop()
                continue
            if index == len(positions):
                if answer:
                    ctx.log('提示', '请留空按回车确认，或使用回溯')
                    continue
                write_attachment_links(ctx, file, original, positions, choices)
                return
            selected = candidate if not answer else None
            if selected:
                answer = '确认匹配'
            elif answer and answer != '/':
                selected = next((p for p in files if p.name == answer), None)
                if selected is None:
                    selected = next((p for i, p in enumerate(files) if answer == str(i+1) or answer.lower() == letters(i)), None)
                if selected is None:
                    ctx.log('警告', f'找不到对应文件：{answer}')
                    continue
            if selected is not None and selected in choices:
                ctx.log('提示', '该附件已选用，请选择其他文件或跳过')
                continue
            choices.append(selected)
            ctx.log('回答', f'{answer} - {selected.name}' if selected else '（跳过）')


def write_attachment_links(ctx, file, original, positions, choices):
    newline = '\r\n' if '\r\n' in original else '\n'
    inserts = []
    for index, ((offset, _), selected) in enumerate(zip(positions, choices)):
        if selected is None:
            continue
        href = quote(selected.name, safe='')
        legacy = '/' + '/'.join(quote(p, safe='') for p in selected.relative_to(ctx.project / 'public').parts)
        section_start = positions[index-1][0] if index else 0
        if any(f'href="{url}"' in original[section_start:offset] for url in (href, legacy)):
            ctx.log('跳过', '本题已有相同附件链接')
            continue
        inserts.append((offset, newline + f'<a href="{href}" download>' + newline + '    文件' + newline + '</a>' + newline * 2))
    for offset, value in reversed(inserts):
        original = original[:offset] + value + original[offset:]
    ctx.write(file, original)
