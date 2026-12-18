# -*- coding: utf-8 -*-
"""跨平台回归：Windows 专属模块不许拖垮 Linux 启动。

背景：README 曾写「Windows / Linux 均直接启动」，而 `framework/search_engine.py`
顶部无条件 `import winreg`——这个模块在启动链路里被导入，Linux 下主程序连启动
都失败。现在改为 `sys.platform` 守卫，这里钉住「没有注册表时也能跑」。
"""
import ast
import pathlib

import pytest

from framework import search_engine


def test_registry_search_is_noop_without_winreg(monkeypatch):
    """没有 winreg 时注册表查询返回 None，交给其它策略，不抛异常。"""
    monkeypatch.setattr(search_engine, "winreg", None)
    engine = search_engine.SearchEngine()
    assert engine.search_registry("记事本", ["notepad.exe"]) is None


@pytest.mark.parametrize("module", ["search_engine"])
def test_no_windows_only_import_at_module_level(module):
    """顶层 import winreg 会让 Linux 直接 ImportError，只许写在函数里。"""
    path = pathlib.Path(__file__).resolve().parents[1] / "framework" / (module + ".py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    top = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            top += [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            top.append((node.module or "").split(".")[0])
    assert "winreg" not in top, "winreg 必须是函数内导入或 sys.platform 守卫下的导入"
