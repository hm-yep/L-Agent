# -*- coding: utf-8 -*-
"""麦克风录音（PyAudio）→ 单声道 16k WAV 字节。

只负责录音，不负责识别：识别交给 framework.voice_input（独立子进程），
避免 Qt 与 CTranslate2 同进程导致的原生崩溃。

PyAudio 是可选依赖；没装时抛出带安装命令的 RecorderError，
由界面提示，不让主程序崩。
"""
import io
import threading
import wave

from framework.utils import logger

_RATE = 16000
_CHANNELS = 1
_SAMPLE_WIDTH = 2      # paInt16
_CHUNK = 1024


class RecorderError(RuntimeError):
    """录音不可用（缺依赖 / 没有麦克风 / 设备被占用）。"""


class Recorder:
    """一次录音会话：start() 开始，stop() 返回 WAV 字节。"""

    def __init__(self):
        self._pa = None
        self._stream = None
        self._thread = None
        self._frames = []
        self.recording = False

    def start(self):
        try:
            import pyaudio
        except ImportError as e:
            raise RecorderError(
                "语音输入需要 PyAudio：pip install pyaudio") from e
        try:
            self._pa = pyaudio.PyAudio()
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=_CHANNELS,
                rate=_RATE,
                input=True,
                frames_per_buffer=_CHUNK,
            )
        except Exception as e:  # noqa: BLE001 没有设备/被占用都要给人话
            self._close()
            raise RecorderError(
                f"打不开麦克风：{type(e).__name__}: {e}\n"
                "请检查系统麦克风权限，或确认设备没有被其他程序占用。"
            ) from e

        self._frames = []
        self.recording = True
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="voice-recorder")
        self._thread.start()
        logger.info("[Voice] 开始录音")

    def _loop(self):
        while self.recording:
            try:
                self._frames.append(
                    self._stream.read(_CHUNK, exception_on_overflow=False))
            except Exception as e:  # noqa: BLE001 设备热拔等
                logger.warning(f"[Voice] 录音中断: {e}")
                break

    def stop(self) -> bytes:
        self.recording = False
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self._close()

        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(_CHANNELS)
            w.setsampwidth(_SAMPLE_WIDTH)
            w.setframerate(_RATE)
            w.writeframes(b"".join(self._frames))
        self._frames = []
        logger.info("[Voice] 录音结束")
        return buf.getvalue()

    def _close(self):
        if self._stream is not None:
            try:
                self._stream.stop_stream()
            except Exception:
                pass
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None

    @property
    def seconds(self) -> float:
        return len(b"".join(self._frames)) / (_RATE * _SAMPLE_WIDTH * _CHANNELS)
