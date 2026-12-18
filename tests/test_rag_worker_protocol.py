# -*- coding: utf-8 -*-
"""RAG 子进程协议：冻结环境用回环 socket，开发环境仍用 stdin/stdout。

背景（真 BUG）：打包成窗口化 exe 后子进程没有可用的 stdin/stdout，
在 `_worker_main` 里第一次 print 就抛 OSError [Errno 22]，PyInstaller
把它弹成「Unhandled exception in script」，用户看到的就是「点知识库报错」。
"""

import json
import socket
import threading

import pytest


class _FakeRag:
    """替身引擎：协议层测试不加载真实 BGE。"""

    def __init__(self):
        self.reset_called = False

    def count(self):
        return 7

    def add_text(self, text, source="manual"):
        return 2

    def add_file(self, path):
        return 3

    def search(self, query, top_k=3):
        return [{"text": "命中片段", "score": 0.9, "source": "doc"}]

    def format_context(self, hits, max_chars=2000):
        return "CTX"

    def reset(self):
        self.reset_called = True


@pytest.fixture()
def worker(monkeypatch):
    import framework.rag_engine as engine
    monkeypatch.setattr(engine, "RagEngine", lambda: _FakeRag())
    from framework import rag_worker
    return rag_worker


def test_socket_channel_speaks_json_lines(worker):
    """一条回环连接收发 JSON 行：count / search / 未知操作都如实回。"""
    a, b = socket.socketpair()
    rw = a.makefile("rwb")
    thread = threading.Thread(target=worker._serve, args=(rw, rw), daemon=True)
    thread.start()
    peer = b.makefile("rwb")

    def ask(req):
        peer.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
        peer.flush()
        return json.loads(peer.readline().decode("utf-8"))

    assert ask({"op": "count"}) == {"ok": True, "count": 7}
    assert ask({"op": "search", "query": "x"})["hits"][0]["text"] == "命中片段"
    bad = ask({"op": "no_such"})
    assert bad["ok"] is False and "未知操作" in bad["error"]

    peer.close()
    b.close()
    a.close()


def test_worker_main_picks_socket_when_port_given(worker, monkeypatch):
    """带端口走 socket 分支；不带端口退回 stdio（开发用）。"""
    calls = []
    monkeypatch.setattr(worker, "_serve_socket",
                        lambda port: calls.append(("socket", port)))
    monkeypatch.setattr(worker, "_serve_stdio",
                        lambda: calls.append(("stdio", None)))

    monkeypatch.setattr(worker.sys, "argv", ["app", "--rag-worker", "45678"])
    worker._worker_main()
    monkeypatch.setattr(worker.sys, "argv", ["app", "--rag-worker"])
    worker._worker_main()
    assert calls == [("socket", 45678), ("stdio", None)]


def test_client_writes_over_socket_when_available(monkeypatch):
    """主进程侧：有 socket 连接时请求走 socket，不再碰子进程 stdin。"""
    from framework import rag_client

    a, b = socket.socketpair()
    monkeypatch.setattr(rag_client, "_RW", a.makefile("rwb"),
                        raising=False)
    rag_client._write_request('{"op": "ping"}')
    line = b.makefile("rwb").readline().decode("utf-8")
    assert json.loads(line) == {"op": "ping"}
    b.close()
    a.close()


def test_builtin_index_is_usable_without_any_optional_package(tmp_path):
    """内置轻量索引：不装 langchain/torch 也能入库、检索、重启后还在。

    打包版 exe 排除了 torch，以前的 RAG 一装不上可选依赖就整个不可用，
    用户点「知识库」只能看到「缺少依赖」——这一条钉住「装好就能用」。
    """
    from framework.rag_engine import _LocalIndex

    idx = _LocalIndex(str(tmp_path))
    assert idx.count() == 0
    assert idx.add_text("周报：本周完成知识库改造，下周计划做打包验证。",
                        source="周报.txt") == 1
    idx.add_text("会议纪要：讨论了知识库的检索质量与打包体积。",
                 source="会议纪要.md")
    assert idx.count() == 2

    hits = idx.search("知识库检索", top_k=2)
    assert hits and "知识库" in hits[0]["content"]
    assert hits[0]["source"] in ("周报.txt", "会议纪要.md")

    again = _LocalIndex(str(tmp_path))       # 换实例 = 模拟重启
    assert again.count() == 2
    assert again.search("会议纪要")[0]["source"] == "会议纪要.md"

    again.reset()
    assert again.count() == 0
    assert _LocalIndex(str(tmp_path)).count() == 0


def test_engine_falls_back_to_builtin_index(tmp_path, monkeypatch):
    """RagEngine 在只用内置索引时也能走完整链路（入库 → 检索 → 拼上下文）。"""
    monkeypatch.setenv("LINGLING_RAG_BACKEND", "local")
    from framework.rag_engine import RagEngine

    engine = RagEngine(persist_dir=str(tmp_path / "kb"))
    assert engine.count() == 0
    engine.add_text("报销流程：先在系统里提交申请，打印发票交给财务。",
                    source="报销.md")
    assert engine.count() == 1

    hits = engine.search("报销发票")
    assert hits and hits[0]["source"] == "报销.md"
    context = engine.format_context(hits)
    assert "报销.md" in context and "发票" in context
