# -*- coding: utf-8 -*-
"""RAG 客户端：主进程侧，通过子进程调用 RAG

主进程不直接 import langchain / chroma / torch，只调用本模块。
子进程由本模块懒启动，崩溃自动重建。
"""

import json
import os
import queue
import subprocess
import sys
import threading
import time

from framework.utils import logger

_TIMEOUT = float(os.environ.get("RAG_TIMEOUT", "600"))  # 首次含模型下载

_LOCK = threading.Lock()
_PROC = None
_QUEUE = None
_READER = None
_CONN = None      # 冻结环境：回环 socket 的连接（打包版不用 stdin/stdout）
_RW = None        # 上面的连接包出来的一对读写流


def _pump_stdout(proc: subprocess.Popen, q: "queue.Queue"):
    """把子进程 stdout 的行投递到队列；EOF 投 None。"""
    try:
        for raw in proc.stdout:
            q.put(raw)
    finally:
        q.put(None)


def _pump_socket(q: "queue.Queue"):
    """把回环连接上的响应行投递到队列；EOF 投 None。"""
    try:
        for raw in _RW:
            q.put(raw)
    except Exception:      # noqa: BLE001 连接断了按 EOF 处理
        pass
    finally:
        q.put(None)


def _spawn_worker():
    global _PROC, _QUEUE, _READER, _CONN, _RW
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    q = queue.Queue()
    if getattr(sys, "frozen", False):
        import socket

        # PyInstaller 打包后：exe --rag-worker <port>，协议走回环 socket。
        # 窗口化 exe 没有 stdin/stdout（读写抛 OSError 22 并弹错误框），
        # 所以不许再用管道，见 framework/rag_worker.py 顶部说明。
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(45)     # 子进程解包+连回来，超过这个时间就是起不来
        port = listener.getsockname()[1]
        proc = subprocess.Popen(
            [sys.executable, "--rag-worker", str(port)],
            cwd=root,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=os.environ.copy(),   # 继承 HF_ENDPOINT 等
        )
        try:
            conn, _addr = listener.accept()
        except Exception as e:      # noqa: BLE001 子进程没起来要说清是超时
            try:
                listener.close()
                proc.kill()
            except Exception:       # noqa: BLE001
                pass
            raise RuntimeError(
                "RAG 子进程启动失败（45 秒内没有连回来，可能是缺少依赖）"
            ) from e
        finally:
            try:
                listener.close()
            except Exception:       # noqa: BLE001
                pass
        _CONN = conn
        _RW = conn.makefile("rwb")
        reader = threading.Thread(target=_pump_socket, args=(q,),
                                  daemon=True, name="rag-worker-reader")
    else:
        # 开发环境：python -m framework.rag_worker，仍用 stdin/stdout
        proc = subprocess.Popen(
            [sys.executable, "-m", "framework.rag_worker"], cwd=root,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=os.environ.copy(),   # 继承 HF_ENDPOINT 等
        )
        reader = threading.Thread(target=_pump_stdout, args=(proc, q),
                                  daemon=True, name="rag-worker-reader")
    reader.start()
    _PROC, _QUEUE, _READER = proc, q, reader
    logger.info("[RAG] 子进程已启动（与主进程原生库隔离）")


def _get_worker():
    if _PROC is None or _PROC.poll() is not None:
        _drop_worker()
        _spawn_worker()
    return _PROC, _QUEUE


def _drop_worker():
    global _PROC, _QUEUE, _READER, _CONN, _RW
    try:
        if _RW is not None:
            _RW.close()
        if _CONN is not None:
            _CONN.close()
    except Exception:  # noqa: BLE001
        pass
    if _PROC is not None:
        try:
            _PROC.kill()
        except Exception:  # noqa: BLE001
            pass
        try:
            if _PROC.stdin is not None:
                _PROC.stdin.close()
            if _PROC.stdout is not None:
                _PROC.stdout.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            _PROC.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass
    _PROC, _QUEUE, _READER, _CONN, _RW = None, None, None, None, None


def _write_request(line: str):
    """把一行请求写出去：冻结环境走 socket，开发环境走子进程 stdin。"""
    data = (line + "\n").encode("utf-8")
    if _RW is not None:
        _RW.write(data)
        _RW.flush()
        return
    _PROC.stdin.write(data)
    _PROC.stdin.flush()


def _call(req: dict) -> dict:
    """发一条请求，等一条响应；子进程崩溃自动重建重试一次。"""
    req_line = json.dumps(req, ensure_ascii=False)
    with _LOCK:
        last_err = None
        for attempt in (1, 2):
            proc, q = _get_worker()
            try:
                _write_request(req_line)
            except (BrokenPipeError, OSError, AttributeError) as e:
                _drop_worker()
                last_err = e
                logger.warning(f"[RAG] 子进程管道断开（第 {attempt} 次），"
                               "已重建，将重试")
                continue

            deadline = time.monotonic() + _TIMEOUT
            while True:
                remain = deadline - time.monotonic()
                if remain <= 0:
                    _drop_worker()
                    raise RuntimeError(
                        f"RAG 子进程超时（>{_TIMEOUT:.0f}s）")
                try:
                    raw = q.get(timeout=remain)
                except queue.Empty:
                    _drop_worker()
                    raise RuntimeError(
                        f"RAG 子进程超时（>{_TIMEOUT:.0f}s）")
                if raw is None:
                    _drop_worker()
                    last_err = RuntimeError("RAG 子进程异常退出")
                    logger.warning(f"[RAG] 子进程异常退出（第 {attempt} 次），"
                                   "已重建，将重试")
                    break
                try:
                    msg = json.loads(raw.decode("utf-8"))
                    if isinstance(msg, dict) and "ok" in msg:
                        return msg
                except (ValueError, UnicodeDecodeError):
                    # 子进程有第三方库直接往 stdout 打印时，跳过
                    logger.warning(f"[RAG] 忽略非协议输出: {raw[:100]!r}")
                    continue
        raise RuntimeError(
            "RAG 子进程连续崩溃（主程序已隔离保护，其他功能不受影响）"
        ) from last_err


# ============================================================
# 对外接口（在主进程任意地方直接调用）
# ============================================================
def add_text(text: str, source: str = "manual") -> int:
    r = _call({"op": "add_text", "text": text, "source": source})
    if not r.get("ok"):
        raise RuntimeError(r.get("error", "add_text 失败"))
    return int(r.get("chunks", 0))


def add_file(path: str) -> int:
    r = _call({"op": "add_file", "path": path})
    if not r.get("ok"):
        raise RuntimeError(r.get("error", "add_file 失败"))
    return int(r.get("chunks", 0))


def search(query: str, top_k: int = 3) -> list:
    r = _call({"op": "search", "query": query, "top_k": top_k})
    if not r.get("ok"):
        raise RuntimeError(r.get("error", "search 失败"))
    return r.get("hits") or []


def format_context(hits: list, max_chars: int = 2000) -> str:
    r = _call({"op": "format_context", "hits": hits,
               "max_chars": max_chars})
    if not r.get("ok"):
        raise RuntimeError(r.get("error", "format_context 失败"))
    return r.get("text") or ""


def count() -> int:
    try:
        r = _call({"op": "count"})
        return int(r.get("count", 0)) if r.get("ok") else -1
    except Exception:  # noqa: BLE001
        return -1


def reset():
    _call({"op": "reset"})


def warm_up():
    """可选：主进程启动时预热 RAG（会拉起子进程加载模型）。"""
    try:
        _call({"op": "ping"})
        _call({"op": "count"})
        logger.info("[RAG] 子进程预热完成")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[RAG] 预热失败（不影响其他功能）: {e}")