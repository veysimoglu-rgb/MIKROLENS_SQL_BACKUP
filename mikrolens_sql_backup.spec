# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for MIKROLENS SQL BACKUP - portable, installer-free onefile build.

import os

block_cipher = None
BASE_DIR = os.path.abspath(os.path.dirname(SPEC))

a = Analysis(
    ["app.py"],
    pathex=[BASE_DIR],
    binaries=[],
    datas=[
        (os.path.join(BASE_DIR, "assets"), "assets"),
        (os.path.join(BASE_DIR, "config", "config.json"), "config"),
        (os.path.join(BASE_DIR, "languages"), "languages"),
    ],
    hiddenimports=[
        "pyodbc",
        "cryptography",
        "pyzipper",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="MIKROLENS_SQL_BACKUP",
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
    icon=os.path.join(BASE_DIR, "assets", "icon.ico"),
)
