# Editor

在 Windows 上直接编辑本地 Astro 博客里的 Markdown 文章。编辑器把正文和文章信息分开，支持多文档、公式与代码渲染、图片和附件管理、历史版本及本机预览。批处理工具可以整理导出的文章、生成目录和题目数据、切换文章发布状态。

文章字段、资源路径和预览布局针对本项目的博客结构设计。接入其他站点时，请先核对下面的[博客约定](#博客约定)。

## 开始使用

如果已有 `Editor.exe`，把它放在可写目录中双击运行即可。如果拿到的是源码，见[开发与打包](#开发与打包)。

1. 选择包含 `package.json` 和 `src/content` 的博客根目录。以后可从右上角的设置按钮重新选择。
2. 按 **Ctrl+E** 打开文档，或按 **Ctrl+N** 在未命名标签页中开始写作。
3. 按 **Ctrl+S** 保存。新文章第一次保存时，先在博客的 `src/content` 中选择目标位置，再按所在集合补齐并确认 YAML frontmatter。
4. 需要一份独立副本时，点「另存为」或按 **Ctrl+Shift+S**。选择新文件名后继续编辑副本。

新文章默认是草稿。首次保存时，编辑器会根据文件名和目录建议标题、图片目录和附件目录。确认前可修改，必填项需要通过校验。取消选择位置或取消确认，文章仍留在当前标签页。未命名文章插入的图片和附件会先暂存，保存时只写入仍被引用的文件。若保存时资源需要改名或重新定位，编辑器会重置对应文档的撤销记录。

自动保存只写本地草稿，源文章由手动保存更新。历史、草稿和相关资源保存在博客的 `_editor_backups/`。可从「历史版本」比较和恢复内容，「工具 → 恢复未命名草稿」会列出可恢复的新文章。

## 编辑器

| 默认按键 | 操作 |
| --- | --- |
| Ctrl+E / Ctrl+N | 选择文档 / 新建文章 |
| Ctrl+S / Ctrl+Shift+S | 保存 / 另存为 |
| Ctrl+P | 按标题或相对路径查找文档 |
| Ctrl+H | 在正文中查找与替换 |
| Ctrl+Alt+1 到 6 / Ctrl+Alt+0 | 设置标题级别 / 恢复正文 |
| Ctrl+F / Ctrl+Alt+F | 行内公式 / 独立公式 |
| Ctrl+Alt+D | 插入代码块 |
| Enter / Shift+Enter | 新段落 / 换行 |
| Ctrl+Z / Ctrl+Y | 撤销 / 重做 |
| F11 | 切换专注模式 |

打开「配置快捷键」可以修改绑定，包括新建、保存和另存为。也可单击主页「文档编辑器」旁的快捷键更改打开方式。Editor 仅在自身窗口或弹窗处于前台时接管已配置的按键。主页的「快捷键黑名单」可指定必须放行的组合，黑名单中的按键无法绑定。默认放行 Ctrl+Alt+P、Ctrl+Alt+Left、Ctrl+Alt+Right 和 Ctrl+Alt+L。系统保留的按键或其他软件优先处理的按键可能仍然生效。

- **打开与切换**　在文件选择器中用 ↑ ↓ 循环选择，Enter 打开，Esc 返回上一级。点「＋」或双击目录树中文件打开另一个标签，鼠标中键可关闭指定标签。编辑器会记住文章上次的光标位置。
- **写作**　在空段落输入 `/` 或 `／` 选择插入内容。工具菜单中可以编辑自定义模板、表格、列表和待办。模板中的 `{n}` 和 `{cursor}` 分别表示下一个题号和光标落点。
- **显示**　在「从不显示原文」「选中显示原文」「保持显示原文」之间切换。将鼠标移到正文右边缘展开大纲。代码块支持折叠、语言选择、标题和高亮行设置。
- **资源**　将图片或附件拖进正文，手动保存时才写入仍被引用的新资源。将右侧目录树的文章拖进正文，可插入相对链接。工具菜单提供双向链接和发布前检查。
- **批处理**　可从 `_Prepare` 导入文章、处理图片和附件、迁移图片、提取 Base64、修复文档，还能为正式集合生成数据、发布和取消发布。输入范围、具体操作及备份规则见[批处理指南](docs/batch.md)。

## 博客约定

文章放在 `src/content/<集合>/` 下。打开和保存时，编辑器按目标集合检查文章信息。基础字段包括 `title`、`status`、`pubDate` 和 `tags`。草稿的日期要求取决于集合。

| 集合 | 附加字段 |
| --- | --- |
| CTF | `type`、`imageDir`、`downloadDir` |
| DF | `imageDir` |
| Exp | `startDate` |
| Knw | `subject` |

资源目录从博客的 `public` 开始。例如 `imageDir: /Picture/WpCTF/Week1` 对应 `public/Picture/WpCTF/Week1`，正文里的 `<img src="3.png" alt="" />` 只写文件名。站点需要根据文章信息补齐这些相对路径。

### 实时预览

「博客预览」读取当前文章、暂存图片和本地博客样式。需要博客支持的 Node.js 环境、已安装的项目依赖和 `astro.config.mjs`。预览会执行本地配置和插件，仅对信任的博客开启。

Windows 上优先使用独立的 Chrome 窗口，其次是 Edge。启动器退出后，编辑器会先检查页面连接。首屏前意外退出且页面未发送离开信号时，编辑器会尝试另一个可用浏览器。临时断连时，预览保留上一帧并自动重试。可在 `%LOCALAPPDATA%\ArTIEditor\preview.log` 查看启动和退出记录。日志不含文章、文件路径和预览地址。

预览模块会用到 `src/layouts/WPs/WPSlug.astro`、`src/components/WPs/Shared/Article/` 中的 `Hero.astro` 和 `DirJoiner.astro`，以及 `src/styles/global.css`。自定义站点需要相应调整 [blog_preview.mjs](src/blog_preview.mjs)。预览由本机服务提供，可再次点击「博客预览」关闭，不会构建或发布站点。

## 设置与迁移

首次运行可直接在界面中配置，也可参考 [settings.example.json](settings.example.json)。关闭程序后再手动编辑 `settings.json`。若没有配置文件，程序会尝试读取旧版 `%LOCALAPPDATA%\ArTIEditor` 下的设置和快捷键。

- 在右上角「Editor 设置」中修改「应用名称」，保存后立即更新主窗口和设置标题，下次打开预览时也会显示新名称。名称过长时按钮显示「应用设置」。清空或点「恢复默认」再保存，名称会变回 `Editor`。也可以在配置里写 `"app_name": "我的笔记"`。修改显示名称不会重命名 `Editor.exe`。
- 可执行版把 `settings.json` 放在 exe 同目录，源码版放在仓库根目录。移动时一起复制程序与配置文件。
- `project` 支持绝对路径和相对于配置文件的路径，例如 `../blog`。博客和 Editor 一起迁移时可保持相对位置。
- `source` 为批处理的输入父目录，可留空。相对路径从博客根目录开始计算。`collection` 为 `CTF` 或 `DF`。
- `backup` 控制任务写入前备份，`auto_save` 控制本地草稿，默认均为 `true`。`shortcuts` 与 `shortcut_blacklist` 保存按键配置。

## 开发与打包

使用 Windows 和带 Tk 的 Python 3.13。在仓库根目录用 PowerShell 运行下列命令。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/app.py
```

运行单元测试，或查看命令行入口支持的参数。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
.\.venv\Scripts\python.exe src/cli.py --help

node tests/test_preview_retry.mjs
```

Windows 下可用独立隐藏桌面执行窗口自检。测试使用临时博客和配置，隐藏桌面只隔离窗口和输入，仍共享本机文件和剪贴板。

```powershell
.\.venv\Scripts\python.exe tests/isolated_gui.py --timeout 120 -- .\.venv\Scripts\python.exe src/app.py --gui-self-test
```

打包成单文件 `dist/Editor.exe`。打包配置包含拖放组件和预览脚本，Node.js 与博客依赖由本机提供。

```powershell
.\.venv\Scripts\python.exe -m pip install -r packaging/requirements.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm packaging/Editor.spec
```

| 路径 | 内容 |
| --- | --- |
| `src/app.py`、`src/cli.py` | 图形界面和命令行入口 |
| `src/engine/` | 两个入口共用的文章处理、数据生成、发布和备份逻辑 |
| `src/document_*.py`、`src/body_editor.py` | 多标签工作区、历史、保存和正文编辑 |
| `src/blog_preview.py`、`src/blog_preview.mjs` | 预览窗口和本机渲染服务 |
| `tests/` | 单元测试和独立的窗口自检脚本 `gui_self_test.py` |
| `packaging/` | PyInstaller 配置与构建依赖 |

[维护日志](维护日志/README.md) 中的 Markdown 随项目公开。个人设置、草稿、运行日志、调试截图、备份和本机构建产物不纳入 Git。博客是单独的项目，请在博客自己的忽略规则中排除 `_editor_backups/`。
