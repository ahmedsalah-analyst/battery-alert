# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

# tray icons + the whole web UI folder (html/css/js/icons)
datas = [
    ('battery.png', '.'),
    ('battery_green.png', '.'),
    ('battery_red.png', '.'),
    ('ui', 'ui'),
]
binaries = []
hiddenimports = ['pystray._win32']

# pywebview ships its own JS shim and the WinForms/EdgeChromium backend
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
hiddenimports += ['webview.platforms.winforms', 'webview.platforms.edgechromium']


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'customtkinter', 'tkinter', 'numpy', 'PIL.ImageTk'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Battery Alert',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['battery.ico'],
)
