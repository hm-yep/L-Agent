# -*- coding: utf-8 -*-
"""Windows exe 启动器。

替代原来的两个 bat：
- 双击 exe：启动桌面助手
- exe --api：桌面助手 + 后台 API 服务（网页调试台 http://127.0.0.1:8000/）

环境变量沿用 bat 中的国内镜像设置，避免打包后首次语音/模型下载卡住。
子进程入口（--voice-worker / --rag-worker）由 main.py 在导入 Qt 之前处理。
"""

import multiprocessing
import os
import sys

# PyInstaller onefile 会把子进程重新拉起为 `<exe> --voice-worker` 等；
# freeze_support 必须在导入 main.py（进而导入 Qt）之前执行。
multiprocessing.freeze_support()

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from main import main  # noqa: E402  # 子进程分支需要在 main.py 顶层先处理

if __name__ == "__main__":
    main()
