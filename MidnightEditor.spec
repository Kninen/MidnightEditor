# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Midnight Editor (notepad.py + icon512.png, icon.png)

try:
    from PyInstaller.utils.hooks import collect_submodules, collect_all
    _jsbeautifier_all = collect_submodules('jsbeautifier')
except Exception:
    _jsbeautifier_all = []

try:
    from PyInstaller.utils.hooks import collect_all
    _black_datas, _black_binaries, _black_hidden = collect_all('black')
except Exception:
    _black_datas = _black_binaries = _black_hidden = []

try:
    from PyInstaller.utils.hooks import collect_all
    _autopep8_datas, _autopep8_binaries, _autopep8_hidden = collect_all('autopep8')
except Exception:
    _autopep8_datas = _autopep8_binaries = _autopep8_hidden = []

a = Analysis(
    ['notepad.py'],
    pathex=[],
    binaries=_black_binaries + _autopep8_binaries,
    datas=[('icon.png', '.')] + _black_datas + _autopep8_datas,
    hiddenimports=(
        ['jsbeautifier', 'black', 'autopep8', 'multiprocessing', 'multiprocessing.managers']
        + _jsbeautifier_all
        + _black_hidden
        + _autopep8_hidden
    ),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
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
    name='MidnightEditor',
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
    icon='icon512.png',
)
