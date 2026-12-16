"""Project selection and portable Editor settings."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from editor_settings import DEFAULT_APP_NAME, resolve_path, source_for_project, valid_project
from editor_theme import MUTED


def browse_project(parent, current, home, *, missing=False):
    title = '找不到博客，请选择包含 package.json 和 src/content 的根目录' if missing else '选择博客根目录'
    initial = current or home
    while True:
        try:
            if initial and not initial.is_dir():
                initial = initial.parent if initial.parent.is_dir() else home
        except OSError:
            initial = home
        chosen = filedialog.askdirectory(parent=parent, title=title, mustexist=True,
                                          initialdir=str(initial or ''))
        if not chosen:
            return None
        project = resolve_path(chosen, home)
        if valid_project(project):
            return project
        messagebox.showwarning('请选择博客根目录',
            '所选文件夹中需要有 package.json 文件和 src/content 目录。\n'
            '如果选到了 src 或 content，请返回博客根目录重新选择。', parent=parent)
        initial = project.parent if project else home


def show_settings(editor):
    if editor.busy or editor.page == 'editor':
        return
    dialog = tk.Toplevel(editor)
    dialog.withdraw()
    dialog.title(editor.app_name + ' 设置')
    dialog.transient(editor)
    dialog.resizable(True, False)
    body = ttk.Frame(dialog, padding=18)
    body.pack(fill='both', expand=True)
    body.columnconfigure(0, weight=1)
    name = tk.StringVar(dialog, editor.app_name)
    project = tk.StringVar(dialog, editor.project.get())
    source = tk.StringVar(dialog, editor.source.get())
    collection = tk.StringVar(dialog, editor.collection.get())
    backup = tk.BooleanVar(dialog, editor.backup.get())
    drafts = tk.BooleanVar(dialog, editor.auto_save.get())
    home = editor.settings.home
    previous = editor.last_project
    previous_source = editor.last_source

    def select_blog():
        nonlocal previous, previous_source
        chosen = browse_project(dialog, resolve_path(project.get(), home), home)
        if chosen:
            previous_source = source_for_project(source.get(), previous, chosen, previous_source)
            source.set(str(previous_source or ''))
            previous = chosen
            project.set(str(chosen))
        return chosen

    def select_input():
        nonlocal previous_source
        chosen = filedialog.askdirectory(parent=dialog, title='选择包含 _Prepare 的输入父目录',
                                          mustexist=True)
        if chosen:
            previous_source = None
            source.set(chosen)

    def apply(event=None):
        chosen = resolve_path(project.get(), home)
        changed_paths = (project.get(), source.get()) != (editor.project.get(), editor.source.get())
        if changed_paths:
            if not valid_project(chosen):
                chosen = select_blog()
                if not chosen:
                    return
            folder = source_for_project(source.get(), previous, chosen, previous_source)
            if source.get().strip() and not folder:
                messagebox.showwarning('输入目录无效', '请重新选择输入父目录或留空。', parent=dialog)
                return
            editor.set_project(chosen, folder)
        editor.set_app_name(name.get())
        editor.collection.set(collection.get())
        editor.backup.set(backup.get())
        editor.auto_save.set(drafts.get())
        dialog.destroy()
        editor.save_settings(explicit=True)

    fields = ttk.Frame(body)
    fields.grid(row=0, column=0, columnspan=2, sticky='ew')
    fields.columnconfigure(0, weight=1)
    for row, title, value, caption, action in (
            (0, '应用名称', name, '恢复默认', lambda: name.set(DEFAULT_APP_NAME)),
            (2, '博客根目录', project, '浏览…', select_blog),
            (4, '输入父目录（可选，处理文章时读取其中的 _Prepare）', source, '浏览…', select_input)):
        ttk.Label(fields, text=title).grid(row=row, column=0, columnspan=2, sticky='w')
        ttk.Entry(fields, textvariable=value, width=48).grid(row=row+1, column=0, sticky='ew', pady=(4,10))
        ttk.Button(fields, text=caption, command=action).grid(row=row+1, column=1, padx=(8,0), pady=(4,10))
    options = ttk.Frame(body)
    options.grid(row=4, column=0, columnspan=2, sticky='ew')
    ttk.Label(options, text='处理规则').pack(side='left', padx=(0,10))
    ttk.Combobox(options, textvariable=collection, values=('CTF','DF'), state='readonly', width=7).pack(side='left')
    ttk.Checkbutton(body, text='处理任务写入前备份文件和图片', variable=backup).grid(
        row=5, column=0, columnspan=2, sticky='w', pady=(12,4))
    ttk.Checkbutton(body, text='自动保存本地草稿（源文件仍需手动保存）', variable=drafts).grid(
        row=6, column=0, columnspan=2, sticky='w', pady=4)
    ttk.Separator(body).grid(row=7, column=0, columnspan=2, sticky='ew', pady=14)
    ttk.Label(body, text='配置文件  ' + str(editor.settings.path or '临时设置'), foreground=MUTED,
              wraplength=round(470*editor.ui_scale)).grid(row=8, column=0, columnspan=2, sticky='w')
    footer = ttk.Frame(body)
    footer.grid(row=9, column=0, columnspan=2, sticky='ew', pady=(16,0))
    ttk.Button(footer, text='保存', command=apply).pack(side='right')
    ttk.Button(footer, text='取消', command=dialog.destroy).pack(side='right', padx=8)
    dialog.bind('<Escape>', lambda _: dialog.destroy())
    dialog.bind('<Return>', apply)
    editor.center_dialog(dialog)
    dialog.grab_set()
    dialog.focus_set()
