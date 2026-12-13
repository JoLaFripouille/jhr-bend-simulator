# -*- mode: python ; coding: utf-8 -*-


import sys
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata
root=Path(SPECPATH).parent
notices=[(str(Path(sys.base_prefix)/"LICENSE.txt"),"licenses/python")]
for package in ("vtk","cadquery-ocp-novtk","cadquery-ocp-proxy","PySide6-Essentials","shiboken6","ezdxf","reportlab"):
    notices.extend(copy_metadata(package))

a = Analysis(
    [str(root/'jhr_bend.py')],
    pathex=[],
    binaries=[],
    datas=notices+[('jhr-bend.ico', '.'), ('../LVD.json', '.'), ('../Doigt-LVD.json', '.'), ('../VERSION', '.'), ('../LICENSE', '.')],
    hiddenimports=['vtkmodules.vtkRenderingOpenGL2', 'vtkmodules.vtkInteractionStyle', 'vtkmodules.vtkRenderingFreeType', 'PySide6.QtSvg'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='JHRBend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(root/'windows/jhr-bend.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='JHRBend',
)
