# -*- coding: utf-8 -*-
"""RAG 子进程：独立加载知识库（内置索引，可选 LangChain + Chroma + BGE）

为什么必须独立子进程：
    主进程加载了 PyQt5 / OpenCV / PyTorch 等原生库。实测 PyQt5 与
    HuggingFaceEmbeddings 底层的 PyTorch 在同一进程共存时，加载完
    嵌入模型就会触发访问冲突（Windows 退出码 0xC0000005），Python
    层异常钩子捕获不到，整个程序无声闪退。

    因此知识库跑在专用子进程里：
      - 默认用内置索引（纯标准库，装好即用、不下载模型）
      - 装了 requirements-rag.txt 且模型已缓存时才加载 langchain/chroma/torch
      - 父进程与子进程之间用 JSON 行协议通信（冻结环境走回环 socket）
      - 子进程崩溃只影响当次请求（自动重建），主程序不崩

子进程入口：python -m framework.rag_worker
"""

import json
import sys

from framework.utils import logger


def _redirect_logs_to_stderr():
    """worker 的 stdout 是协议通道，日志必须走 stderr。"""
    import logging
    for h in list(logger.handlers):
        if getattr(h, "stream", None) is sys.stdout:
            logger.removeHandler(h)
            logger.addHandler(logging.StreamHandler(sys.stderr))


def _handle(rag, req: dict) -> dict:
    op = req.get("op")
    if op == "ping":
        return {"ok": True, "pong": True}
    if op == "count":
        return {"ok": True, "count": rag.count()}
    if op == "add_text":
        n = rag.add_text(req["text"], source=req.get("source", "manual"))
        return {"ok": True, "chunks": n, "total": rag.count()}
    if op == "add_file":
        n = rag.add_file(req["path"])
        return {"ok": True, "chunks": n, "total": rag.count()}
    if op == "search":
        hits = rag.search(req["query"], top_k=int(req.get("top_k", 3)))
        return {"ok": True, "hits": hits}
    if op == "format_context":
        text = rag.format_context(req.get("hits") or [],
                                  max_chars=int(req.get("max_chars", 2000)))
        return {"ok": True, "text": text}
    if op == "reset":
        rag.reset()
        return {"ok": True}
    return {"ok": False, "error": f"未知操作: {op}"}


def _worker_main():
    """子进程入口：有端口参数走本机回环 socket，否则走 stdin/stdout。

    打包成窗口化 exe（console=False）后，子进程没有可用的 stdin/stdout
    管道，读写会直接抛 OSError [Errno 22]，PyInstaller 还会把这行异常弹成
    「Unhandled exception in script」挡住用户界面——这就是「一点知识库就
    报错」的真凶。冻结环境改走回环 socket（与语音子进程的文件通道同理），
    stdio 只留给 `python -m framework.rag_worker` 的开发场景。
    """
    port = None
    if len(sys.argv) >= 3:
        try:
            port = int(sys.argv[2])
        except ValueError:
            port = None
    if port:
        _serve_socket(port)
        return
    _serve_stdio()


def _serve_socket(port: int):
    """连回主进程监听的端口，用同一条连接做请求/响应。"""
    import socket

    try:
        conn = socket.create_connection(("127.0.0.1", port), timeout=120)
    except OSError:
        return      # 主进程已经不等了，安静退出，不弹窗
    with conn:
        rw = conn.makefile("rwb")
        _serve(rw, rw)


def _serve_stdio():
    """开发场景：stdin 读请求、stdout 写响应；取不到流就安静退出。"""
    _redirect_logs_to_stderr()
    try:
        print("[RAG] 子进程就绪（与主进程原生库隔离）",
              file=sys.stderr, flush=True)
    except Exception:      # noqa: BLE001 窗口化 exe 的 stderr 可能不可写
        pass
    stdin = getattr(sys.stdin, "buffer", None)
    stdout = getattr(sys.stdout, "buffer", None)
    if stdin is None or stdout is None:
        return             # 没有协议通道，宁可退出也不抛一个弹窗出来
    _serve(stdin, stdout)


def _serve(stdin, stdout):
    """JSON 行协议主循环：读一行请求，写一行响应。"""
    # 延迟初始化：第一次请求才决定用内置索引还是向量库（见 RagEngine）
    from framework.rag_engine import RagEngine
    rag = RagEngine()
    for raw in stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            req = json.loads(line.decode("utf-8"))
            resp = _handle(rag, req)
        except Exception as e:  # noqa: BLE001
            resp = {"ok": False, "error_type": type(e).__name__,
                    "error": str(e)}
        try:
            stdout.write((json.dumps(resp, ensure_ascii=False) + "\n")
                         .encode("utf-8"))
            stdout.flush()
        except OSError:
            # 主进程已退出/重启，管道断开时安静收工，不要抛 traceback
            break


if __name__ == "__main__":   # python -m framework.rag_worker
    _worker_main()