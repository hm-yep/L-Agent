# -*- mode: python ; coding: utf-8 -*-
"""凌零桌面AI助手 Windows 单文件 exe 打包配置。

构建方式：python tools/build_exe.py
"""

import os

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))
ICON = os.path.join(ROOT, "assets", "icon.ico")

datas = [
    (os.path.join(ROOT, "assets"), "assets"),
    (os.path.join(ROOT, "docs", "QUICK_START.md"), "docs"),
]
# 文档工厂的模板与字体等资源必须随包走，否则 exe 里生成 PPT/PDF 会缺模板。
for package in ("pptx", "docx", "openpyxl", "reportlab", "matplotlib"):
    datas.extend(collect_data_files(package))

# 语音链路：录音走 pyaudio，转写走 faster-whisper/ctranslate2/av，
# 都是懒加载且带原生 DLL/模型资源，静态分析收不全，这里显式整包收进来。
# 没装的环境（只跑桌面版不装语音）直接跳过，不能让打包整体失败。
binaries = []
hiddenimports = []
# 只收资源与原生库，不做 collect_all / collect_submodules：
# 扫子模块会在 PyInstaller 的隔离子进程里 import faster_whisper.vad →
# onnxruntime，而那个子进程一 import onnxruntime 就崩（0xC0000409）。
# 这些模块本身由 modulegraph 顺着 framework 的懒加载 import 静态找到。
for package in ("pyaudio", "faster_whisper", "ctranslate2", "av"):
    try:
        datas.extend(collect_data_files(package))
        binaries.extend(collect_dynamic_libs(package))
    except Exception as exc:      # noqa: BLE001 缺包只警告，不影响其它功能
        print("[spec] 跳过语音依赖 {}: {}".format(package, exc))

# onnxruntime 只在开启 VAD 时才需要，而打包环境里它和 ctranslate2 的原生库
# 冲突（worker 进程 0xC0000005），所以 voice_input 已关掉 VAD，这里不再收录，
# 同时把 onnxruntime 排除出模块分析（hooks_contrib 的钩子会 import_library 崩）。

for package in ("framework", "ui", "api"):
    hiddenimports.extend(collect_submodules(package))
hiddenimports.extend([
    "PyQt5.QtCore",
    "PyQt5.QtGui",
    "PyQt5.QtWidgets",
    "PyQt5.QtWebEngineWidgets",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
])

block_cipher = None

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "IPython",
        "jupyter",
        "pytest",
        "torch",
        "tensorflow",
        # onnxruntime 不走模块分析：hooks_contrib 的 hook-onnxruntime 会
        # collect_dynamic_libs → import_library，隔离子进程一 import 就崩。
        # 它已作为整目录数据放进来，运行期从 _MEIPASS 直接 import。
        "onnx",
        "onnxruntime",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="凌零桌面AI助手",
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
    icon=ICON,
)
