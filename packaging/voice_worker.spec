# -*- mode: python ; coding: utf-8 -*-
"""验证用：不含 Qt 的 onedir 语音 worker 打包配置。

目的：证明「剥离 PyQt5 后，ctranslate2 能否正常加载并完成转写」，
用来区分主程序崩溃是单文件 _MEIPASS 的 Qt/ctranslate2 冲突，
还是 ctranslate2 本身在冻结环境里就跑不起来。
"""

import os

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = os.path.dirname(SPECPATH)

binaries = []
datas = []

# 语音链路的原生库与资源：静态分析收不全，显式整包收进来。
# 缺包只警告，不能让打包整体失败。
for package in ("ctranslate2", "av", "pyaudio"):
    try:
        binaries.extend(collect_dynamic_libs(package))
    except Exception as exc:            # noqa: BLE001
        print("[spec] collect_dynamic_libs 跳过 {}: {}".format(package, exc))

try:
    datas.extend(collect_data_files("faster_whisper"))
except Exception as exc:                # noqa: BLE001
    print("[spec] collect_data_files 跳过 faster_whisper: {}".format(exc))

hiddenimports = [
    "faster_whisper",
    "ctranslate2",
    "av",
    "pyaudio",
    "tokenizers",
    "huggingface_hub",
    "framework.voice_input",
    "framework.utils",
]

block_cipher = None

a = Analysis(
    [os.path.join(SPECPATH, "voice_worker_entry.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PyQt5",
        "PyQt6",
        "tkinter",
        "matplotlib",
        "pandas",
        "scipy",
        # VAD 已关闭（vad_filter=False），不需要 onnxruntime / onnx
        "onnxruntime",
        "onnx",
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
    [],
    exclude_binaries=True,
    name="voice_worker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="voice_worker",
)
