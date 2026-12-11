# -*- coding: utf-8 -*-
"""独立语音 worker 入口：只含语音依赖，不加载 PyQt5。"""
from framework import voice_input

voice_input._worker_main()
