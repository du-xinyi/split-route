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
# Qt 6.5 起 xcb 平台插件依赖 libxcb-cursor。构建机没有它，就打不进包，
# 打出的程序在同样缺它的系统上会直接中止，所以宁可现在停下。
if not any(name.startswith("libxcb-cursor.so") for name, *_ in a.binaries):
    raise SystemExit("错误：构建机缺少 libxcb-cursor0，请先安装：sudo apt install libxcb-cursor0")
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
