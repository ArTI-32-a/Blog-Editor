"""Optional live preview. The article is never written into Astro's content tree."""
from pathlib import Path
import ctypes
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import messagebox
import webbrowser

from editor_settings import DEFAULT_APP_NAME
from engine.core import split_document


def _browsers():
    # Prefer Chrome. Some Edge installations exit cleanly shortly after the
    # first navigation in a fresh app profile, before displaying the article.
    for name in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'):
        for home in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
            if os.getenv(home):
                browser = Path(os.environ[home]) / name
                if browser.is_file():
                    yield browser
                    break


def _browser():
    return next(_browsers(), None)


def _spawn(*args, **options):
    """Do not pass PyInstaller's temporary DLL search path to Node or Chromium."""
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        return subprocess.Popen(*args, **options)
    kernel = ctypes.windll.kernel32
    previous = ctypes.create_unicode_buffer(32768)
    length = kernel.GetDllDirectoryW(len(previous), previous)
    if not 0 < length < len(previous) or not kernel.SetDllDirectoryW(None):
        return subprocess.Popen(*args, **options)
    try:
        return subprocess.Popen(*args, **options)
    finally:
        kernel.SetDllDirectoryW(previous.value)


def _trace(event):
    """Bounded local diagnostics. Never log the URL, document or exception text."""
    home = os.getenv('LOCALAPPDATA')
    if not home:
        return
    log = Path(home) / 'ArTIEditor' / 'preview.log'
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        mode = 'w' if log.exists() and log.stat().st_size >= 64 * 1024 else 'a'
        with log.open(mode, encoding='utf8') as stream:
            stream.write(time.strftime('%Y-%m-%d %H:%M:%S ') + event + '\n')
    except OSError:
        pass


class ViewerSession:
    """A browser launcher may exit while the real window continues polling."""
    def __init__(self):
        self.displayed = False
        self.leaving = False
        self.exited = False
        self.deadline = 0

    def activity(self, now, event='alive'):
        self.displayed |= event == 'displayed'
        self.leaving = event == 'leaving'
        self.deadline = now + 5

    def check_exit(self, code, now):
        if not self.exited:
            self.exited = True
            self.deadline = now + 5
            _trace(f'browser process exited ({code})')
        if now < self.deadline:
            return None
        if not self.displayed:
            _trace('exit before first frame' + (' (page left)' if self.leaving else ''))
        # A launcher can exit with code 0 even if the first frame never arrived.
        # A pagehide beacon still lets the user cancel a slow startup.
        if not self.displayed and not self.leaving:
            return 'fallback'
        return 'error' if code else 'closed'


def _launch(project, app_name=DEFAULT_APP_NAME):
    node = shutil.which('node')
    if not node:
        raise ValueError('请先安装博客所需的 Node.js 22.12 或更新版本，再开启实时预览。')
    if not (project / 'astro.config.mjs').is_file() or not (project / 'node_modules/astro').is_dir():
        raise ValueError('此博客缺少 astro.config.mjs 或 Astro 依赖。请检查博客目录并安装项目依赖。')
    script = Path(__file__).resolve().with_suffix('.mjs')
    if not script.is_file():
        raise ValueError('找不到预览模块 blog_preview.mjs，请检查应用安装。')
    return _spawn([node, str(script)], cwd=project, stdin=subprocess.PIPE,
                  env={**os.environ, 'EDITOR_DISPLAY_NAME': app_name},
                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                  encoding='utf8', errors='replace',
                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def _snapshot(editor, project):
    text = editor.body_editor
    file = Path(editor.document_path).resolve().relative_to(project)
    data = split_document(editor.document_front)[0]
    data.setdefault('title', file.stem)
    if not isinstance(data.get('tags'), list):
        data['tags'] = []
    staged = {Path(target).relative_to(project / 'public').as_posix(): str(temp)
              for target, temp in text.assets.staged.items()}
    return dict(body=text.get('1.0', 'end-1c'), file=file.as_posix(), data=data, staged=staged)


def _position(text):
    start, end = text.yview()
    return round(min(1., max(0., start / max(.00001, 1. - end + start))), 5)


class Preview:
    """Own one short-lived Node worker and a browser view across editor tabs."""
    def __init__(self, editor):
        self.editor = editor
        self.project = Path(editor.document_context.project).resolve()
        self.node = _launch(self.project, getattr(editor, 'app_name', DEFAULT_APP_NAME))
        self.inbox, self.outbox = queue.SimpleQueue(), queue.SimpleQueue()
        self.stopped = threading.Event()
        self.page_left = self.dismiss = False
        self.geometry = None
        self.browser = None
        self.viewer = ViewerSession()
        self.browsers = iter(_browsers())
        self.last = self.position = None
        self.check_at = 0
        self.url = None
        self.job = editor.after(10, self.tick)
        _trace('start')
        threading.Thread(target=self.read, daemon=True).start()
        threading.Thread(target=self.write, daemon=True).start()

    def read(self):
        error = ''
        with self.node.stdout as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                except ValueError:
                    if 'Error' in line:
                        error = line[:240]
                    continue
                if isinstance(record, dict):
                    self.inbox.put(record)
        code = self.node.wait()
        if not self.stopped.is_set():
            _trace(f'node process exited ({code})')
        self.inbox.put({'error': error or f'预览进程意外停止（退出码 {code}），请检查 Node.js 和博客依赖。'})

    def write(self):
        # A cold Node startup or a large code block must not block Tk on a full pipe.
        try:
            with self.node.stdin as stream:
                while not self.stopped.is_set():
                    packet = self.outbox.get()
                    if packet is None:
                        break
                    stream.write(json.dumps(packet, ensure_ascii=False, default=str) + '\n')
                    stream.flush()
                # EOF alone could mean a broken pipe. Only ask the browser to
                # close when Editor explicitly requested it.
                if self.dismiss:
                    stream.write('{"close":true}\n')
                    stream.flush()
        except (OSError, ValueError):
            if not self.stopped.is_set():
                self.inbox.put({'error':'与本地预览进程的连接中断。请重新打开博客预览。'})

    def open_browser(self, url):
        if not re.fullmatch(r'http://127\.0\.0\.1:\d{1,5}/[0-9a-f]{48}/', url):
            raise ValueError('预览地址无效。')
        self.url = url
        browser = next(self.browsers, None)
        if not browser:
            _trace('default browser')
            if not webbrowser.open_new(url):
                raise ValueError('请安装 Edge 或 Chrome 后重试。')
            return
        from ctypes.wintypes import RECT
        app = self.editor
        rect = RECT(0, 0, app.winfo_screenwidth(), app.winfo_screenheight())
        ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0)
        scale = app.ui_scale
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        minimum, _ = app.minsize()
        split = max(minimum + 16, round(width * .56))
        original = app.state()
        if original == 'zoomed':
            app.state('normal')
            app.update_idletasks()
        self.geometry = original, app.geometry()
        # On a narrow screen allow the preview to overlap the sidebar instead of
        # shrinking the main window below its existing minimum size.
        left = rect.left + min(split, max(0, width - round(380 * scale)))
        self.window_args = [
            '--window-position=' + str(round(left / scale)) + ',' + str(round(rect.top / scale)),
            '--window-size=' + str(round((rect.right - left) / scale)) + ',' + str(round(height / scale))]
        try:
            self.start_browser(browser)
        except OSError:
            alternate = next(self.browsers, None)
            if not alternate:
                raise
            self.start_browser(alternate)
        app.geometry(f'{split-16}x{height-round(45*scale)}+{rect.left}+{rect.top}')

    def start_browser(self, browser):
        # A separate profile keeps drafts out of the user's normal browser cache
        # and prevents a running browser session from reusing its own geometry.
        profile = TemporaryDirectory(prefix='arti-browser-', ignore_cleanup_errors=True)
        args = [str(browser), '--app=' + self.url, '--user-data-dir=' + profile.name,
                '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
                '--disable-background-mode', '--disable-sync', *self.window_args]
        _trace('launch ' + browser.name)
        self.viewer = ViewerSession()
        process = self.browser = _spawn(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
        def cleanup():
            # The process may only have handed the window to another process.
            # Keep its profile available until the preview session also ends.
            process.wait()
            self.stopped.wait()
            self.node.wait()
            profile.cleanup()
        threading.Thread(target=cleanup, daemon=True).start()

    def check_browser(self, now):
        if self.browser is None or (code := self.browser.poll()) is None:
            return
        result = self.viewer.check_exit(code, now)
        if result == 'fallback':
            alternate = next(self.browsers, None)
            if not alternate:
                raise ValueError('预览浏览器未能连接到本机服务。请检查 Chrome 或 Edge 后重试。')
            self.start_browser(alternate)
        elif result == 'error':
            raise ValueError(f'预览浏览器意外退出（退出码 {code}）。请重新打开博客预览。')
        return result == 'closed'

    def tick(self):
        if self.stopped.is_set():
            return
        self.job = None
        app = self.editor
        text = getattr(app, 'body_editor', None)
        if not text or not text.winfo_exists() or Path(app.document_context.project).resolve() != self.project:
            close(app, 'document left')
            return
        try:
            while not self.inbox.empty():
                msg = self.inbox.get()
                if 'error' in msg:
                    raise ValueError(msg['error'])
                if msg.get('viewer') in ('opened', 'alive', 'leaving', 'displayed'):
                    if msg['viewer'] != 'alive':
                        _trace('page ' + msg['viewer'])
                    self.viewer.activity(time.monotonic(), msg['viewer'])
                if msg.get('pageLeft'):
                    # A reload can race the unload beacon. Drain the queue
                    # before acting, in case the same page already reconnected.
                    self.page_left = True
                elif msg.get('viewer'):
                    self.page_left = False
                if 'url' in msg:
                    self.open_browser(msg['url'])
                if 'position' in msg and self.last and self.last['file'] == Path(app.document_path).relative_to(self.project).as_posix():
                    top, bottom = text.yview()
                    text.yview_moveto(min(1., max(0., float(msg['position']))) * (1. - bottom + top))
                    self.position = _position(text)
            now = time.monotonic()
            if self.check_browser(now) or (self.page_left and self.browser is None):
                close(app, 'viewer left', dismiss=False)
                return
            packet = {}
            if now >= self.check_at:
                self.check_at = now + .55
                draft = _snapshot(app, self.project)
                if draft != self.last:
                    packet.update(draft)
                    self.last = draft
            current = _position(text)
            if packet or current != self.position:
                self.position = packet['position'] = current
                self.outbox.put(packet)
            self.job = app.after(75, self.tick)
        except (tk.TclError, ValueError, OSError) as error:
            close(app, 'failed ' + type(error).__name__, dismiss=False)
            messagebox.showerror('博客预览', str(error), parent=app)

    def stop(self, dismiss=True):
        self.dismiss = dismiss
        self.stopped.set()
        self.outbox.put(None)
        if self.job is not None:
            self.editor.after_cancel(self.job)
        if self.geometry:
            state, geometry = self.geometry
            self.editor.geometry(geometry)
            if state == 'zoomed':
                self.editor.state(state)
        # Closing stdin shuts the worker even when the main program exits.
        def reap():
            try:
                self.node.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.node.terminate()
                self.node.wait()
        threading.Thread(target=reap, daemon=True).start()


def close(editor, reason='editor close', *, dismiss=True):
    preview = getattr(editor, 'blog_preview', None)
    if preview is not None:
        editor.blog_preview = None
        _trace(reason)
        preview.stop(dismiss=dismiss)


def toggle(editor):
    if getattr(editor, 'blog_preview', None) is not None:
        close(editor)
    elif getattr(editor, 'body_editor', None):
        try:
            project = Path(editor.document_context.project).resolve()
            trusted = getattr(editor, '_preview_trusted', set())
            if project not in trusted:
                if not messagebox.askyesno('信任此博客的预览配置？',
                        f'博客目录\n{project}\n\n预览会运行这里的 Astro 配置和插件。'
                        '编辑器只把草稿传给本机预览，不会保存或发布文章。'
                        '\n\n仅在信任此目录时继续。本次启动期间记住此选择。',
                        parent=editor, default=messagebox.NO):
                    return
                editor._preview_trusted = trusted | {project}
            editor.blog_preview = Preview(editor)
        except (OSError, ValueError) as error:
            _trace('startup failed ' + type(error).__name__)
            messagebox.showerror('博客预览', str(error), parent=editor)
