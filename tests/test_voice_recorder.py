# -*- coding: utf-8 -*-
"""录音器：没有麦克风 / 没装 PyAudio 时也要有明确行为，不能拖垮主程序。"""
from framework import voice_recorder


def test_stop_without_start_returns_valid_empty_wav():
    """空会话也能产出合法的 WAV 头，交给识别端不会炸。"""
    r = voice_recorder.Recorder()
    wav = r.stop()
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    assert len(wav) == 44          # 只有文件头
    assert r.seconds == 0


def test_error_type_is_a_runtime_error():
    """界面统一按 RuntimeError 捕获并把 str(e) 显示给用户。"""
    assert issubclass(voice_recorder.RecorderError, RuntimeError)
