# -*- mode: python ; coding: utf-8 -*-
"""Build the single-file Windows application with drag-and-drop and Astro preview."""
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

src = Path(SPECPATH).resolve().parent / 'src'
datas, binaries, hiddenimports = collect_all('tkinterdnd2')
# blog_preview.py locates the Node worker next to itself at runtime.
datas.append((str(src / 'blog_preview.mjs'), '.'))

a = Analysis(
    [str(src / 'app.py')],
    pathex=[str(src), str(src.parent / 'tests')],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hooksconfig={'matplotlib': {'backends': ['Agg']}},
    excludes=['lxml', 'PySide6', 'PyQt5', 'PyQt6', 'scipy', 'pandas', 'IPython',
              'torch', 'pytest', 'html5lib'],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ArTIEditor',
    console=False,
    upx=False,
)
