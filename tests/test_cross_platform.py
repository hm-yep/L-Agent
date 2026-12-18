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


@pytest.mark.parametrize("module", ["search_engine", "volume_controller"])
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


@pytest.mark.parametrize("module", ["volume_controller"])
def test_windows_only_ctypes_attr_is_platform_guarded(module):
    """`ctypes.windll` / `ctypes.oledll` 在 Linux 上不存在，顶层直接访问会让
    模块导入即 AttributeError。只在 sys.platform 守卫分支里允许出现。"""
    path = pathlib.Path(__file__).resolve().parents[1] / "framework" / (module + ".py")
    tree = ast.parse(path.read_text(encoding="utf-8"))

    def _is_platform_guard(node):
        return (isinstance(node, ast.If)
                and isinstance(node.test, ast.Compare)
                and isinstance(node.test.left, ast.Attribute)
                and node.test.left.attr == "platform")

    offenders = []
    for node in tree.body:                       # 只看模块顶层语句
        if _is_platform_guard(node):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Attribute) and sub.attr in ("windll", "oledll"):
                offenders.append("line %d: %s" % (sub.lineno, sub.attr))
    assert not offenders, "顶层直接访问 Windows 专属 ctypes 属性：" + "；".join(offenders)


def test_volume_controller_imports_off_windows_and_degrades(monkeypatch):
    """把 sys.platform 改成 linux 重新导入：模块照常导入，不碰 windll / oledll，
    公开函数安静降级（读音量 -1、设音量 -1、设应用音量空列表）。"""
    import importlib
    import sys

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delitem(sys.modules, "framework.volume_controller", raising=False)
    try:
        mod = importlib.import_module("framework.volume_controller")
        assert mod._ole32 is None and mod._kernel32 is None and mod._user32 is None
        assert mod.get_system_volume() == -1
        assert mod.set_system_volume(30) == -1
        assert mod.set_app_volume("不存在", 30) == []
    finally:
        sys.modules.pop("framework.volume_controller", None)
