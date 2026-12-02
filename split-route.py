#!/usr/bin/env python3
"""启动入口：./split-route.py

用任何 python3 运行都会自动切换到项目的 .venv（不存在时先用 uv 创建），
打包后的可执行文件不做这一步。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.realpath(__file__))
VENV = os.path.join(ROOT, ".venv")
VENV_PYTHON = os.path.join(VENV, "bin", "python")


def ensure_venv():
    if getattr(sys, "frozen", False) or os.path.realpath(sys.prefix) == os.path.realpath(VENV):
        return
    if not os.path.exists(VENV_PYTHON):
        print("未找到 .venv，正在用 uv 创建……", file=sys.stderr)
        try:
            # --inexact：不删除已装的构建依赖
            subprocess.run(["uv", "sync", "--inexact"], cwd=ROOT, check=True)
        except FileNotFoundError:
            sys.exit("错误：未找到 uv，请先安装：https://docs.astral.sh/uv/")
        except subprocess.CalledProcessError as e:
            sys.exit(f"错误：uv sync 失败（退出码 {e.returncode}）")
    # 与 source .venv/bin/activate 等效的环境变量，子进程也能用到
    os.environ["VIRTUAL_ENV"] = VENV
    os.environ["PATH"] = os.path.join(VENV, "bin") + os.pathsep + os.environ.get("PATH", "")
    os.environ.pop("PYTHONHOME", None)
    os.execv(VENV_PYTHON, [VENV_PYTHON, os.path.realpath(__file__), *sys.argv[1:]])


ensure_venv()

sys.path.insert(0, ROOT)

from split_route.app import main  # noqa: E402

sys.exit(main())
