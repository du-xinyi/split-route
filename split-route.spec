# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 配置，由 build.sh 调用：python -m PyInstaller split-route.spec
from pathlib import Path

ROOT = Path(SPECPATH)

a = Analysis(
    [str(ROOT / "split-route.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "assets" / "fonts"), "assets/fonts"),  # 字体和它们的许可文件
        (str(ROOT / "assets" / "icon.svg"), "assets"),
    ],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="split-route",
    console=False,
    strip=False,
    upx=False,
)
