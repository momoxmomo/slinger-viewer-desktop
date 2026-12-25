# -*- mode: python ; coding: utf-8 -*-
# 使い方: pyinstaller --noconfirm --clean SlingerViewer.spec
import os
import sys
from pathlib import Path

binaries = []
options = {}
if sys.platform == 'win32':
    # VLC の部品を同梱し、exe を動かす PC に VLC が無くても映るようにする
    vlc = Path(os.environ.get('VLC_DIR', r'C:\Program Files\VideoLAN\VLC'))
    if not (vlc / 'libvlc.dll').exists():
        raise SystemExit(f'VLC(64bit) not found: {vlc}')
    binaries += [(str(vlc / n), 'vlc') for n in ('libvlc.dll', 'libvlccore.dll')]
    skip = {'gui', 'lua', 'visualization', 'stream_out', 'access_output', 'mux', 'services_discovery', 'control'}
    for f in (vlc / 'plugins').rglob('*.dll'):
        if f.parent.name not in skip:
            binaries.append((str(f), str(Path('vlc') / f.parent.relative_to(vlc))))
    options['icon'] = 'icon.ico'

a = Analysis(['run.py'], binaries=binaries, hiddenimports=[],
             excludes=['PySide6.QtQuick', 'PySide6.QtQml', 'PySide6.QtPdf', 'tkinter', 'PyQt6'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='SlingerViewer', console=False, upx=False, **options)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name='SlingerViewer')
