# -*- coding: utf-8 -*-
"""工作台主窗口测试：可最大化、真实数据、关闭不退出、状态可记住。

全部在离屏 Qt 下跑，不联网、不调模型、不打开系统文件管理器。
数据目录由 tests/conftest.py 的 LINGLING_DATA_DIR 隔离。
"""

import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QEvent, QMimeData, Qt, QUrl  # noqa: E402
from PyQt5.QtGui import QCloseEvent, QDropEvent, QKeyEvent  # noqa: E402
from PyQt5.QtWidgets import (QApplication, QFileDialog, QLabel, QLineEdit,
                             QMainWindow, QPushButton)  # noqa: E402

from framework import config, evolve_memory  # noqa: E402
from framework.core import Framework  # noqa: E402
from ui import icons  # noqa: E402
from ui.grant_card import GrantCard  # noqa: E402
from ui.workspace_window import (HIDDEN_IN_NAV, OPERATION_ROWS, PAGE_DEFS,  # noqa: E402
                                 WorkspaceWindow, _PlanAskCard, page_index)


# 必须保留 QApplication 引用：写成 `QApplication.instance() or QApplication([])`
# 而不赋值，新建的 app 会被立刻 GC，之后构造 QWidget 会原生崩溃（退出码 127）。
_APP = None


@pytest.fixture
def fw_and_window(tmp_path):
    global _APP
    _APP = QApplication.instance() or QApplication([])
    fw = Framework.instance()
    for store in (fw.trajectory, fw.prefs, fw.rules):
        if store is not None:
            store.clear()
    fw.memory.history = []
    fw.memory.facts = []        # 长期记忆也在用例句的用例里被写过，逐例清干净
    fw.tasks.deliveries = []
    path = str(tmp_path / "workspace.ini")
    # 多智能体 / 知识库都是全局开关（还可能来自本机 user_settings.json）：
    # 开着时发送会改走编排或先检索，靠「按发送 → fw 收到指令」断言的用例
    # 就会看到空列表。逐例固定为关，测发送路径的用例才不依赖外部设置。
    saved_flags = (config.MULTI_AGENT_ENABLED, config.KB_ENABLED)
    config.MULTI_AGENT_ENABLED = False
    config.KB_ENABLED = False
    w = WorkspaceWindow(fw, settings_path=path)
    yield fw, w, path
    config.MULTI_AGENT_ENABLED, config.KB_ENABLED = saved_flags
    w.detach()
    w.hide()


def test_is_a_standard_resizable_main_window(fw_and_window):
    """不是无边框小面板：要能靠系统按钮/双击标题栏最大化。"""
    _fw, w, _path = fw_and_window
    assert isinstance(w, QMainWindow)
    assert not w.windowFlags() & Qt.FramelessWindowHint
    # 系统标题栏只写「工作台」：品牌名在窗口内左侧导航顶部（brand 标签）
    # 已经有了，标题栏再重复一遍，在任务栏和标题栏之间会显得啰嗦。
    assert w.windowTitle() == "工作台"
    assert w.minimumWidth() >= 900 and w.minimumHeight() >= 600


def test_six_pages_are_real(fw_and_window):
    _fw, w, _path = fw_and_window
    # 偏好页与规则页合并成「自我进化」，本机访问页撤掉：8 - 2 = 6
    assert w._stack.count() == len(PAGE_DEFS) == 6
    for i, (key, title, _hint) in enumerate(PAGE_DEFS):
        w.switch_page(i)
        assert w._title.text() == title
        assert w._stack.currentIndex() == i
        if key in HIDDEN_IN_NAV:
            assert w._nav_buttons[i] is None   # 工程面板不占导航位
        else:
            assert w._nav_buttons[i].isChecked()


def test_pages_are_built_lazily_then_prewarmed(fw_and_window):
    """点开工作台不再一口气建六页：构造只建对话页，其余页切过去/空闲时再建。

    六页全建要一秒（用户点开就是干等），所以页面改成懒加载：栈里先放空
    占位占住下标，真正要显示时才建；打开后由空闲定时器一页一页补齐。
    """
    _fw, w, _path = fw_and_window
    built = [k for k, _t, _h in PAGE_DEFS if w._page_refresh.get(k)]
    assert built == ["chat"]                       # 构造只建对话页
    assert w._stack.count() == len(PAGE_DEFS)      # 下标仍然留好，不是删页

    w.switch_page(page_index("evolve"))
    assert w._page_refresh.get("evolve")           # 切过去就现建
    assert w._page_widgets.get("evolve") is not None

    # 空闲预热：一次建一页，全建完后自己停表
    w._start_prewarm()
    for _ in range(len(PAGE_DEFS) + 1):
        w._prewarm_step()
    assert all(w._page_refresh.get(k) for k, _t, _h in PAGE_DEFS)
    assert not w._prewarm_timer.isActive()


def test_trace_page_hidden_from_nav_but_reachable(fw_and_window):
    """工程面板不进左侧导航：5 个页签，切过去时不许留一个「亮着却不对应」的项。"""
    _fw, w, _path = fw_and_window
    buttons = [b for b in w._nav_buttons if b is not None]
    assert len(buttons) == 5
    assert "执行轨迹" not in [b.text().strip() for b in buttons]

    w.switch_page(page_index("trace"))
    assert w._title.text() == "执行轨迹"
    assert not any(b.isChecked() for b in buttons)

    w.switch_page(page_index("chat"))
    assert w._nav_buttons[page_index("chat")].isChecked()


def test_trace_entry_lives_in_about_page(fw_and_window):
    """入口收在关于页：那张卡上有摘要，按钮真的能跳到轨迹页。"""
    _fw, w, _path = fw_and_window
    w.switch_page(page_index("about"))
    assert w._trace_summary_label.text()          # 不进去也知道里面有没有东西
    btn = next(b for b in w.findChildren(QPushButton)
               if "打开执行轨迹" in b.text())
    btn.click()
    assert w._stack.currentIndex() == page_index("trace")
    assert w._title.text() == "执行轨迹"


def test_no_top_menu_bar(fw_and_window):
    """顶行「文件/编辑/窗口/工具/帮助/关于」已撤掉：那排菜单又丑又没人点。

    窗口级操作（主题/最大化/回桌宠）都在顶栏，退出走桌宠右键菜单与托盘。
    """
    _fw, w, _path = fw_and_window
    assert w.menuBar().actions() == []
    joined = "".join(a.text() for a in w.menuBar().actions())
    for name in ("文件", "编辑", "窗口", "帮助", "关于"):
        assert name not in joined


def test_first_open_maximizes(fw_and_window, monkeypatch):
    """点开就铺满屏幕，符合「打开然后界面最大化」的预期。"""
    _fw, w, _path = fw_and_window
    calls = []
    monkeypatch.setattr(w, "showMaximized", lambda: calls.append("max"))
    monkeypatch.setattr(w, "showNormal", lambda: calls.append("normal"))
    w.open_workspace()
    assert "max" in calls
    assert w._max_state is True
    assert "还原" in w._maximize_btn.text()


def test_toggle_maximize_is_reversible(fw_and_window):
    _fw, w, _path = fw_and_window
    w._apply_maximize(True)
    assert w._max_state is True and "还原" in w._maximize_btn.text()
    w.toggle_maximize()
    assert w._max_state is False and "最大化" in w._maximize_btn.text()
    w.toggle_maximize()
    assert w._max_state is True


def test_chat_page_shows_real_history_and_escapes_html(fw_and_window):
    fw, w, _path = fw_and_window
    fw.memory.add("user", "你好<script>alert(1)</script>")
    fw.memory.add("assistant", "遵命，这就去办")
    w._refresh_chat()
    # 气泡是 QLabel，天然不执行 script，只需确认文本原样渲染、不丢内容
    texts = [b.text() for b in w._chat_list.findChildren(QLabel)
             if b.objectName() in ("bubbleMe", "bubbleAi")]
    joined = "\n".join(texts)
    assert "遵命" in joined
    assert "你好" in joined
    assert "<script>alert(1)</script>" in joined, "用户输入应原样显示为文本"


def test_sending_from_workspace_goes_to_framework(fw_and_window, monkeypatch):
    fw, w, _path = fw_and_window
    seen = []
    monkeypatch.setattr(fw, "send_command", lambda text: seen.append(text))
    w._chat_input.setText("加个待办：交周报")
    w._send()
    assert seen == ["加个待办：交周报"]
    assert w._chat_input.text() == ""


def test_pick_file_adds_attachment_without_sending(fw_and_window, monkeypatch):
    """选文件只把文件挂进附件区，不直接读、也不自动发送。

    两条都重要：直接发等于替用户做决定；直接读则是绕过授权链——读本机文件
    要过 path_guard 和授权卡，入口再方便也不能把这道关（这个项目真正的边界
    就在那一步）绕过去。附件先挂卡片上，回车时才由 _send 拼成指令、仍走原路。
    """
    fw, w, _path = fw_and_window
    from ui import file_picker

    picked = "D:/资料/季度 报告.pdf"
    # 打桩的是多选版：_pick_file 走 pick_files，桩错了会弹真文件框把测试挂死
    monkeypatch.setattr(file_picker, "pick_files", lambda *a, **k: [picked])
    sent = []
    monkeypatch.setattr(fw, "send_command", lambda text: sent.append(text))

    w._pick_file()

    assert picked in w._attached_files, "选中的文件应挂到附件区"
    assert sent == [], "选完文件不该自动发送"


def test_pick_file_cancel_keeps_input_untouched(fw_and_window, monkeypatch):
    """取消选择（空路径）不能把用户已经打了一半的话清掉。"""
    _fw, w, _path = fw_and_window
    from ui import file_picker

    monkeypatch.setattr(file_picker, "pick_files", lambda *a, **k: [])
    w._chat_input.setText("先写着这句")
    w._pick_file()
    assert w._chat_input.text() == "先写着这句"


def test_floating_bar_survives_focus_loss_while_picking(fw_and_window, monkeypatch):
    """文件选择框抢焦点时，浮动输入条不能按「失焦即收起」把自己关掉。

    这是这次改动最容易踩的地方：输入条本来一失焦就 hide()，而 QFileDialog
    是模态的、必然抢走焦点。不拦这一下，用户还在挑文件，输入条已经没了；
    挑完回来还得重新唤出一次。
    """
    from PyQt5.QtCore import QEvent
    from PyQt5.QtGui import QFocusEvent

    from ui import file_picker
    from ui.input_dialog import InputDialog

    bar = InputDialog()
    bar.show()
    try:
        # 选文件过程中：失焦不许收起
        bar._picking = True
        bar.focusOutEvent(QFocusEvent(QEvent.FocusOut))
        assert bar.isVisible(), "选文件期间把输入条收起来了"

        # 平时：失焦照旧收起（不能因为加了保护就再也不收）
        bar._picking = False
        bar.focusOutEvent(QFocusEvent(QEvent.FocusOut))
        assert not bar.isVisible()
    finally:
        bar.close()


def test_floating_bar_pick_file_fills_command(fw_and_window, monkeypatch):
    """浮动输入条选完普通文件：填指令、光标在末尾、且不自动发送。"""
    from ui import file_picker
    from ui.input_dialog import InputDialog

    bar = InputDialog()
    picked = "C:/资料/周报.txt"
    monkeypatch.setattr(file_picker, "pick_file", lambda *a, **k: picked)
    submitted = []
    bar.command_submitted.connect(lambda t: submitted.append(t))
    try:
        bar._pick_file()
        assert bar._edit.text() == file_picker.compose_command(picked)
        assert bar._edit.cursorPosition() == len(bar._edit.text())
        assert bar._picking is False, "选完必须复位，否则输入条再也不收起"
        assert submitted == [], "选完文件不该直接提交"
    finally:
        bar.close()


def test_floating_bar_pick_ppt_enters_doc_edit(fw_and_window, monkeypatch):
    """选到 PPT/Word：不进「读一下」，直接进入「等待修改要求」。

    「修改文件」从桌宠右键菜单撤掉了，入口并进聊天框：选完这份文档，
    输入框里留一句「要怎么改」，下一句话就是修改指令。
    """
    from ui import file_picker
    from ui.input_dialog import InputDialog

    for picked in ("C:/资料/季度汇报.pptx", "C:/资料/方案.docx"):
        bar = InputDialog()
        monkeypatch.setattr(file_picker, "pick_file", lambda *a, **k: picked)
        got = []
        bar.document_picked.connect(lambda p: got.append(p))
        try:
            bar._pick_file()
            assert got == [picked], "选中文档要交给主程序进入修改流程"
            assert bar._edit.text() == "", "不该再填「读一下」占住输入框"
            assert "怎么改" in bar._edit.placeholderText()
        finally:
            bar.close()
        # 下一次弹出（普通对话）必须恢复默认提示，不能把「要怎么改」带出去
        bar.popup_at(100, 100)
        assert "怎么改" not in bar._edit.placeholderText()
        bar.close()


def test_kb_toggle_never_blocks_the_ui(fw_and_window, monkeypatch):
    """点「知识库」不能在界面线程里等子进程。

    知识库跑在独立子进程里（原生库隔离），入库文件一多，查询块数也要
    几百毫秒；以前「点一下开关」就是同步去查，整窗假死，用户看到的是
    「点了知识库就报错/没反应」。现在必须立刻返回，结果由信号回填。
    """
    _fw, w, _path = fw_and_window
    calls = []

    def _slow(op, paths=None, text=""):
        calls.append(op)
        time.sleep(0.6)          # 假装模型加载很久
        return {"count": 7}, ""

    monkeypatch.setattr("ui.workspace_window._kb_do", _slow)
    started = time.perf_counter()
    w._refresh_kb_count()
    cost = (time.perf_counter() - started) * 1000
    assert cost < 200, "开知识库不能在界面线程里同步等待：%.0fms" % cost
    assert "正在检查" in w._kb_count.text()

    for _ in range(80):          # 后台跑完，结果排队回主线程再改标签
        QApplication.processEvents()
        if "已入库" in w._kb_count.text():
            break
        time.sleep(0.05)
    assert calls == ["count"]
    assert "已入库 7 块" in w._kb_count.text()


def test_kb_send_waits_for_a_busy_job_instead_of_skipping(
        fw_and_window, monkeypatch):
    """开着知识库时发送要等前一个任务收尾，不能静默按「没开知识库」发。

    刚点亮开关会先查一次块数：这时立刻提问，旧实现直接跳过检索发原句，
    用户看到的就是「知识库开了但没用上」。
    """
    fw, w, _path = fw_and_window
    sent = []
    monkeypatch.setattr(fw, "send_command", lambda text: sent.append(text))
    monkeypatch.setattr("ui.workspace_window._kb_do",
                        lambda op, paths=None, text="": ({"ctx": ""}, ""))
    w.switch_page(page_index("chat"))
    w._kb_job_cb = lambda *_a: None       # 假装块数检查还在跑
    w._start_kb_search("这个项目用什么框架")

    assert "知识库正在准备" in w._feedback.text()
    assert sent == [], "任务没回来就把问题按原样发出去了"

    w._kb_job_cb = None
    for _ in range(100):
        QApplication.processEvents()
        if sent:
            break
        time.sleep(0.02)
    assert sent == ["这个项目用什么框架"]


def test_evolve_page_shows_preferences_and_facts(fw_and_window):
    """事实、喜好、经验都在同一张「记忆」表里，靠类型列区分。

    这一页以前是三张独立表（长期记忆 / 偏好 / 规则），但它们本质都是
    「聊完学到、下次要用的东西」，拆三块只让人来回看，所以合成一张表。
    """
    fw, w, _path = fw_and_window
    fw.prefs.observe("我喜欢深色 PPT")
    fw.memory.remember_fact("我周三下午三点开会")

    w.switch_page(page_index("evolve"))
    table = w._memory_table
    assert table.rowCount() >= 2
    bodies = [table.item(r, 1).text() for r in range(table.rowCount())]
    # 偏好列是一句人话（「文档配色：深色」），不是 doc_theme 这种键名
    assert any("深色" in t for t in bodies), bodies
    assert any("开会" in t for t in bodies), bodies
    kinds = {table.item(r, 0).text() for r in range(table.rowCount())}
    assert {"事实", "喜好"} <= kinds, kinds
    # 来源列仍要说清这条记忆是怎么来的
    sources = {table.item(r, 2).text() for r in range(table.rowCount())}
    assert sources & {"规则命中", "模型归纳", "从别处导入"}, sources
    assert "共" in w._evolve_summary.text() and "记忆" in w._evolve_summary.text()


def test_memory_page_can_filter_and_search(fw_and_window):
    """筛选 chip 与搜索框真的收窄列表，不是摆设。"""
    fw, w, _path = fw_and_window
    fw.prefs.observe("我喜欢深色 PPT")
    fw.memory.remember_fact("我周三下午三点开会")
    w.switch_page(page_index("evolve"))
    assert w._memory_table.rowCount() >= 2

    w._set_memory_filter("fact")
    assert w._memory_table.rowCount() == 1
    assert w._memory_table.item(0, 0).text() == "事实"
    assert w._memory_chips["fact"].isChecked()
    assert not w._memory_chips["all"].isChecked()

    w._set_memory_filter("all")
    w._memory_search.setText("开会")
    assert w._memory_table.rowCount() == 1
    assert "开会" in w._memory_table.item(0, 1).text()
    w._memory_search.setText("")


def test_rules_page_shows_real_rules(fw_and_window):
    fw, w, _path = fw_and_window
    fw.trajectory.start_turn(pre_hash="a")
    for _ in range(2):
        fw.trajectory.append(
            "quality", action="web_search", source="system", ok=False,
            note="资料与查询关键词零重合")
    fw.trajectory.end_turn(post_hash="b", undo_ledger=None)
    fw.rules.learn(fw.trajectory.events())
    assert fw.rules.all(), "应先真的归纳出规则"
    w.switch_page(page_index("evolve"))
    table = w._memory_table
    assert table.rowCount() >= 1
    kinds = [table.item(r, 0).text() for r in range(table.rowCount())]
    assert "经验" in kinds
    # 规则族显示成人话，而不是 search_too_broad 这种技术名
    bodies = [table.item(r, 1).text() for r in range(table.rowCount())]
    assert "搜索关键词太宽" in bodies, bodies


def test_trace_page_shows_real_turns(fw_and_window):
    fw, w, _path = fw_and_window
    fw.trajectory.start_turn(pre_hash="a")
    fw.trajectory.append("action", action="todo_add", source="model")
    fw.trajectory.end_turn(post_hash="b", undo_ledger=None)
    w.switch_page(page_index("trace"))
    assert w._trace_table.rowCount() >= 1
    assert "t_" in w._trace_table.item(0, 0).text()
    assert "哈希链" in w._detail_view.toPlainText() or "轮次" in \
        w._detail_view.toPlainText()


def test_timeline_can_be_generated_from_the_window(fw_and_window, tmp_path):
    fw, w, _path = fw_and_window
    fw.trajectory.start_turn(pre_hash="a")
    fw.trajectory.append("preference", source="user",
                         payload={"key": "doc_theme", "value": "深色"})
    fw.trajectory.end_turn(post_hash="b", undo_ledger={"items": [], "spots": []})
    w._timeline_path = str(tmp_path / "timeline.html")
    path = w.generate_timeline()
    assert path and os.path.exists(path)
    body = Path(path).read_text(encoding="utf-8")
    assert "时间线" in body
    assert "doc_theme" in body


def test_delivery_page_shows_real_files(fw_and_window, tmp_path):
    fw, w, _path = fw_and_window
    fake = tmp_path / "报告.pptx"
    fake.write_bytes(b"x")
    fw.tasks.add_delivery("报告.pptx", str(fake), "ppt")
    w.switch_page(page_index("deliveries"))
    assert w._delivery_list.count() >= 1
    assert "报告.pptx" in w._delivery_list.item(0).text()


def test_theme_toggle_changes_stylesheet_and_is_remembered(fw_and_window):
    from ui import theme
    fw, w, path = fw_and_window
    app = QApplication.instance()
    init_theme = w._theme
    before = app.styleSheet()
    w.toggle_theme()
    assert w._theme != init_theme          # 主题真的翻转了
    assert app.styleSheet() != before      # 全局样式表真的换了
    # 样式表挂 QApplication 上，工作台与桌宠侧浮层才会一起换肤
    assert theme.get_theme() == w._theme
    assert w.styleSheet() == ""
    assert not w._theme_btn.icon().isNull()  # 主题按钮用矢量图标，不是字符
    assert w._icon_buttons[w._theme_btn][0] == (
        "sun" if w._theme == "light" else "moon")

    w2 = WorkspaceWindow(fw, settings_path=path)
    try:
        assert w2._theme == w._theme       # 记住了上一次切换后的主题
    finally:
        w2.detach()
        w2.hide()
    w._apply_theme(init_theme)


def test_global_command_bar_present(fw_and_window):
    """底部全局命令栏：占位文案讲清「怎么发」和「能加附件」。"""
    _fw, w, _path = fw_and_window
    assert isinstance(w._chat_input, QLineEdit)
    placeholder = w._chat_input.placeholderText()
    assert "回车" in placeholder and "附件" in placeholder
    seen = []
    w.fw.send_command = lambda t: seen.append(t)
    w._chat_input.setText("加个待办：交周报")
    w._send()
    assert seen == ["加个待办：交周报"]
    assert w._chat_input.text() == ""


def test_voice_button_sits_next_to_input_and_fills_text(fw_and_window):
    """工作台要有语音入口：识别结果回填输入框，但不自动发送。"""
    _fw, w, _path = fw_and_window
    mic = w.findChild(QPushButton, "voiceMic")
    assert mic is not None, "输入框旁应当有语音按钮"
    assert mic.isEnabled()

    # 提示条会起 6 秒 QTimer，离屏测试里窗口销毁后仍会回调 → 换成纯记录
    notes = []
    w._notify = lambda msg, ok=True: notes.append((msg, ok))
    sent = []
    w.fw.send_command = lambda t: sent.append(t)
    w._on_voice_text("  明天下午三点提醒我开会  ", "")
    assert w._chat_input.text() == "明天下午三点提醒我开会"
    assert sent == [], "转写完成后交给用户确认，不能替他发出去"
    assert mic.isEnabled(), "识别结束后按钮要恢复可点"
    assert notes and notes[-1][1] is True


def test_voice_empty_or_failed_keeps_existing_input(fw_and_window):
    """没听清 / 识别失败时，不能把用户已经打好的字冲掉。"""
    _fw, w, _path = fw_and_window
    notes = []
    w._notify = lambda msg, ok=True: notes.append((msg, ok))
    w._chat_input.setText("已有内容")
    w._on_voice_text("", "")
    assert w._chat_input.text() == "已有内容"
    assert notes[-1][1] is False
    w._on_voice_text("", "识别超时")
    assert w._chat_input.text() == "已有内容"
    assert "识别失败" in notes[-1][0] and notes[-1][1] is False
    assert w._voice_btn.isEnabled()


def test_model_switcher_lives_in_composer(fw_and_window):
    """模型切换放在聊天栏：显示当前模型，选中即切、并写入配置。"""
    from PyQt5.QtWidgets import QToolButton
    from framework import config

    _fw, w, _path = fw_and_window
    chip = w.findChild(QToolButton, "modelSwitch")
    assert chip is not None, "聊天栏应当有模型切换按钮"
    assert chip.text() == w._model_label(config.DEEPSEEK_MODEL)
    assert chip.menu() is not None and len(chip.menu().actions()) >= 2

    calls = []
    w.fw.set_ai_config = lambda **kw: calls.append(kw)
    w._notify = lambda msg, ok=True: None
    # 选一个和当前生效值不同的模型，避免被前面测试改过的全局配置影响
    target = next(m for m in config.DEEPSEEK_MODELS
                  if m != config.DEEPSEEK_MODEL)
    w._on_model_changed(target)
    assert calls == [{"model": target}]
    assert chip.text() == w._model_label(target)


def test_model_switch_rolls_back_on_failure(fw_and_window):
    """写配置失败时按钮要退回真实生效值，不能显示成切换成功。"""
    from PyQt5.QtWidgets import QToolButton
    from framework import config

    _fw, w, _path = fw_and_window
    chip = w.findChild(QToolButton, "modelSwitch")
    w._notify = lambda msg, ok=True: None

    def boom(**_kw):
        raise RuntimeError("写配置失败")

    w.fw.set_ai_config = boom
    target = next(m for m in config.DEEPSEEK_MODELS if m != config.DEEPSEEK_MODEL)
    w._on_model_changed(target)
    assert chip.text() == w._model_label(config.DEEPSEEK_MODEL)


def test_web_panel_sits_beside_chat(fw_and_window):
    """内置网页是对话页右边的一块，不是另一个页面。

    展开时对话流与网页同时可见，命令栏留在整页底部——用户可以边看网页边
    下指令，不用先把它收起来才能打字。收起后对话恢复整宽。
    """
    _fw, w, _path = fw_and_window
    w.switch_page(page_index("chat"))
    assert w._web_panel.isHidden(), "默认收起，不占宽度"

    w._toggle_web_panel(True)
    assert not w._web_panel.isHidden(), "展开后应出现在对话页右侧"
    assert not w._cmd_bar.isHidden(), "网页展开时命令栏仍要留在底部"

    # 网页那一侧确实自带输入框（HTML 里的输入区），不是空壳面板
    html = (Path(__file__).resolve().parents[1] / "api" / "static"
            / "index.html").read_text(encoding="utf-8")
    assert "说点什么" in html, "内置网页要有自己的输入框"

    w._toggle_web_panel(False)
    assert w._web_panel.isHidden()


def test_status_bar_keeps_only_feedback(fw_and_window):
    """底部不再常驻指标芯片与模型状态，只留操作反馈那一行。

    轮次 / 事件 / 失败率 / token / 偏好 / 规则 / 哈希链 与模型状态全部撤掉；
    但菜单里的「复制运行状态摘要」要还能复制到同一份内容，不能跟着一起没了。
    """
    _fw, w, _path = fw_and_window
    assert not [c for c in w.findChildren(QLabel)
                if c.objectName() == "statChip"], "底部指标芯片不该再存在"
    labels = [c.text() for c in w._status.findChildren(QLabel)]
    assert not [t for t in labels
                if t.startswith(("轮次", "事件", "失败率", "token", "偏好",
                                  "生效规则", "哈希链"))]
    assert not [t for t in labels if "微调" in t or "云端" in t], \
        "模型状态文字不该再常驻在底部"
    w._refresh_status()
    assert "轮次" in w._status_full and "哈希链" in w._status_full, \
        "复制运行状态摘要的内容要还在"


def test_nav_groups_reflect_live_counts(fw_and_window):
    """左侧导航分组随真实数据刷新（任务 / 交付 / 偏好 / 规则）。"""
    fw, w, _path = fw_and_window
    fw.tasks.add_delivery("报告.pptx", __file__, "ppt")
    fw.prefs.observe("我喜欢深色 PPT")
    w._refresh_status()
    body = w._nav_groups.text()
    assert "待办" in body and "交付" in body
    assert "1 份" in body or "1份" in body
    assert "偏好" in body


def test_geometry_and_maximize_state_are_saved(fw_and_window):
    fw, w, path = fw_and_window
    w._apply_maximize(True)
    w.save_state()
    from PyQt5.QtCore import QSettings
    s = QSettings(path, QSettings.IniFormat)
    assert str(s.value("maximized")).lower() == "true"
    assert s.value("theme") in ("light", "dark")
    assert int(s.value("width")) >= 900


def test_close_hides_but_does_not_quit(fw_and_window):
    """点 X 只回到桌宠，程序继续留在托盘。"""
    _fw, w, _path = fw_and_window
    w.show()
    closed = []
    w.workspace_closed.connect(lambda: closed.append(True))
    event = QCloseEvent()
    w.closeEvent(event)
    assert not event.isAccepted(), "close 要被忽略，窗口只是隐藏"
    assert not w.isVisible()
    assert closed == [True]
    assert QApplication.instance() is not None


def test_hide_to_pet_and_esc(fw_and_window):
    from PyQt5.QtGui import QKeyEvent
    from PyQt5.QtCore import QEvent
    _fw, w, _path = fw_and_window
    w.show()
    ev = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
    w.keyPressEvent(ev)
    assert not w.isVisible()
    w.hide_to_pet()
    assert not w.isVisible()


def test_three_entry_points_are_wired():
    """输入条 / 托盘 / 右键菜单三处都要能点开工作台。"""
    from ui.input_dialog import InputDialog
    from ui.ui_manager import TrayIcon

    assert hasattr(InputDialog, "workspace_requested")
    assert hasattr(TrayIcon, "workspace_requested")
    pet = Path("ui/pet_window.py").read_text(encoding="utf-8")
    assert "open_workspace" in pet
    assert pet.count("workspace_requested.connect") >= 2
    inp = Path("ui/input_dialog.py").read_text(encoding="utf-8")
    assert "工作台" in inp
    tray = Path("ui/ui_manager.py").read_text(encoding="utf-8")
    assert "打开工作台" in tray


def test_detach_stops_timer_and_disconnects(fw_and_window):
    _fw, w, _path = fw_and_window
    assert w._status_timer.isActive()
    w.detach()
    assert not w._status_timer.isActive()
    w.detach()   # 幂等，不抛异常


def test_workspace_qss_has_unified_font_stack(fw_and_window):
    """所有控件统一现代字体栈，不能回退到 Qt 默认的宋体。"""
    _fw, w, _path = fw_and_window
    qss = QApplication.instance().styleSheet()
    assert "font-family" in qss
    assert "Segoe UI" in qss and "Microsoft YaHei" in qss
    # 不能有未替换的占位符，也不能再有写死的微软雅黑单字体
    assert "__FONT_STACK__" not in qss
    assert '"Microsoft YaHei", sans-serif' not in qss


def test_font_sizes_match_workbuddy_reference(fw_and_window):
    """字号阶梯对标 WorkBuddy 截图：精致克制、层级分明，不靠一味放大。

    已开高 DPI + 现代字体栈，13~17px 就足够锐利清晰；上一轮把正文调到
    15 / 标题 21 / 品牌 24 反而偏大，这里按参考图实测值重新锚定。
    """
    from ui.typography import SZ
    assert SZ["body"] == 14, "正文对齐参考图 14px"
    assert SZ["title"] == 17, "页面标题对齐参考图 17px"
    assert SZ["brand"] == 15, "品牌对齐参考图 15px"
    assert SZ["small"] == 13, "导航项对齐参考图 13px"
    # 层级：展示标题 > 标题 > 正文 > 辅助。上限放到 22 是因为页面主标题
    # 要用杂志式的「大标题 + 小说明」落差，这一档只给 display 用
    assert SZ["display"] > SZ["title"] > SZ["body"] > SZ["small"] > SZ["caption"]
    assert max(SZ.values()) <= 22, "除 display 外不应出现更大的字号"
    assert SZ["display"] == 22, "展示标题 22px，只给页面主标题与空态标题"
    _fw, w, _path = fw_and_window
    qss = QApplication.instance().styleSheet()
    assert "font-size: %dpx" % SZ["body"] in qss
    assert "font-size: %dpx" % SZ["title"] in qss


def test_no_hardcoded_font_sizes_left_in_qss():
    """样式模板里 font-size 只能写阶梯占位符，成品 QSS 里不能残留未替换占位符。"""
    import re
    from ui import theme
    hard = re.findall(r"font-size:\s*\d+px", theme.TEMPLATE)
    assert hard == [], "模板里写死了字号: %s" % hard
    for name in ("dark", "light"):
        qss = theme.build_qss(theme.PALETTES[name])
        assert "__" not in qss, "%s 主题有未替换的占位符" % name


def test_bubble_width_is_measured_not_left_to_the_layout(fw_and_window):
    """长回复的气泡宽度按字体度量算死：既不被布局挤成窄列，也不越过上限。"""
    from PyQt5.QtWidgets import QLabel
    fw, w, _path = fw_and_window
    fw.memory.add("assistant", "这是一条很长的回复，" * 40)
    fw.memory.add("user", "短句")
    w._refresh_chat()
    bubbles = [b for b in w._chat_list.findChildren(QLabel)
               if b.objectName() in ("bubbleMe", "bubbleAi")]
    assert len(bubbles) == 2
    ai_bubble, me_bubble = bubbles
    cap = w._bubble_max_w()
    assert ai_bubble.width() <= cap, "气泡不能宽过可视区的固定比例"
    assert ai_bubble.width() >= 300, "长文本要铺到上限附近，不能被挤成窄列"
    assert me_bubble.width() < ai_bubble.width(), "短消息的气泡应跟着收缩"


def test_bubble_text_is_plain_and_never_clipped(fw_and_window):
    """模型回复常带 <p> 标签：气泡只显示纯文本，宽度也不能把标签字符算进去。

    这条同时钉住两个真实故障：富文本标签让测量偏大，以及 padding 之和取小
    了让「你好」这种短句被裁掉最后一个字。
    """
    from PyQt5.QtCore import QRect, Qt
    from PyQt5.QtGui import QFontMetrics
    from PyQt5.QtWidgets import QLabel
    fw, w, _path = fw_and_window
    fw.memory.add("assistant", "<p>我在，有何吩咐？</p>")
    fw.memory.add("user", "你好")
    w._refresh_chat()
    bubbles = [b for b in w._chat_list.findChildren(QLabel)
               if b.objectName() in ("bubbleMe", "bubbleAi")]
    assert [b.text() for b in bubbles] == ["我在，有何吩咐？", "你好"]
    for b in bubbles:
        fm = QFontMetrics(b.font())
        need_w = fm.boundingRect(
            QRect(0, 0, 16777215, 16777215),
            Qt.TextWordWrap | Qt.AlignLeft, b.text()).width()
        assert b.contentsRect().width() >= need_w, "%r 内容区被裁切" % b.text()


def test_wrapped_bubble_gets_enough_height(fw_and_window):
    """两行的长句必须给两行的高：heightForWidth 传不过嵌套布局，实测会被裁掉第二行。"""
    from PyQt5.QtCore import QRect, Qt
    from PyQt5.QtGui import QFontMetrics
    from PyQt5.QtWidgets import QLabel
    fw, w, _path = fw_and_window
    fw.memory.add("assistant", "这是一条会被自动换行的回复，" * 12)
    w._refresh_chat()
    b = [x for x in w._chat_list.findChildren(QLabel)
         if x.objectName() == "bubbleAi"][0]
    fm = QFontMetrics(b.font())
    need_h = fm.boundingRect(
        QRect(0, 0, b.contentsRect().width(), 16777215),
        Qt.TextWordWrap | Qt.AlignLeft, b.text()).height()
    assert need_h > fm.height(), "样例文本确实换行了，否则这条用例没测到东西"
    assert b.contentsRect().height() >= need_h, "长回复的高度不够，最后一行被裁"


def test_read_evidence_card_is_measured_not_squeezed(fw_and_window):
    """读取证据卡和气泡同理：只给 maximumWidth 会被水平布局挤成窄列。"""
    from PyQt5.QtCore import QRect, Qt
    from PyQt5.QtGui import QFontMetrics
    from PyQt5.QtWidgets import QLabel
    fw, w, _path = fw_and_window
    fw._read_log = [{
        "kind": "batch", "name": "批量 7 份", "total": 7, "listed": 4,
        "skipped": 3, "chars": 2310, "limit": 600,
        "note": "还剩 3 份没读", "path": "D:/验收资料/甲.txt",
    }]
    w._refresh_chat()
    cards = [x for x in w._chat_list.findChildren(QLabel)
             if x.objectName() == "grantEvidenceCard"]
    assert len(cards) == 1
    card = cards[0]
    assert card.width() >= 400, "证据卡被挤成窄列，长句读不完整"
    assert "还剩 3 份没读" in card.text()
    fm = QFontMetrics(card.font())
    need_h = fm.boundingRect(
        QRect(0, 0, card.contentsRect().width(), 16777215),
        Qt.TextWordWrap | Qt.AlignLeft, card.text()).height()
    assert card.contentsRect().height() >= need_h, "证据卡最后一行被裁"


def test_plain_text_flattens_model_markup():
    """工作台气泡、桌宠气泡、历史面板共用这一份：块级标签换行、内联标签删除。"""
    from framework.utils import plain_text
    assert plain_text("<p>我在，有何吩咐？</p>") == "我在，有何吩咐？"
    assert plain_text("<p>甲</p><p>乙</p>") == "甲\n\n乙"
    assert plain_text("a <b>粗</b> b") == "a 粗 b"
    assert plain_text("<p>如果 a &lt; b</p>") == "如果 a < b"
    # 完全没有标签的文本一律原样保留，连 & 也不动
    assert plain_text("没有标签的句子") == "没有标签的句子"
    assert plain_text("Q&A 与 5 < 8") == "Q&A 与 5 < 8"


def test_app_font_and_high_dpi_helpers():
    """字体工具：应用字体含界面字体栈，高 DPI 属性可设置。"""
    from PyQt5.QtCore import Qt
    from ui.typography import app_font, enable_high_dpi, install_app_fonts
    f = app_font()
    fams = f.families()
    assert "Microsoft YaHei UI" in fams or "Segoe UI" in fams
    enable_high_dpi()   # 不应抛异常
    app = QApplication.instance()
    install_app_fonts(app)
    assert app.font().families() == f.families()


# ---------------- UI 控件必须真接到项目已有的能力 ----------------
def test_new_conversation_starts_empty_and_keeps_the_old_one(fw_and_window):
    """新建对话 = 多开一条：当前为空，旧记录还在，长期记忆与偏好不动。"""
    fw, w, _path = fw_and_window
    try:
        fw.memory.add_pair("你好", "在的")
        old = fw.memory.current_session_id()
        fw.memory.remember_fact("我叫小明")
        fw.memory.preferences["city"] = "北京"
        w._new_conversation()
        assert fw.memory.history == []
        assert fw.memory.facts == ["我叫小明"]
        assert fw.memory.preferences["city"] == "北京"
        assert fw.memory.current_session_id() != old
        assert any("还没有对话" in b.text()
                   for b in w._chat_list.findChildren(QLabel))
        # 旧对话没有被清掉，切回去两条消息都还在
        assert fw.memory.switch_session(old)
        assert len(fw.memory.history) == 2
    finally:
        fw.memory.clear()


def test_clear_history_is_separate_from_clear_all():
    """新建 / 删除对话不能误用会把长期记忆一起删掉的 clear()。"""
    from pathlib import Path
    src = Path("framework/memory_system.py").read_text(encoding="utf-8")
    ws = Path("ui/workspace_window.py").read_text(encoding="utf-8")
    assert "def clear_history(self)" in src
    assert "def delete_session(self, sid" in src
    assert "memory.new_session()" in ws
    assert "memory.clear()" not in ws


def test_update_button_opens_real_releases_page(fw_and_window, monkeypatch):
    from ui import workspace_window as ws_mod
    _fw, w, _path = fw_and_window
    opened = []

    class FakeDesktop:
        @staticmethod
        def openUrl(url):
            opened.append(url.toString())
            return True

    monkeypatch.setattr(ws_mod, "QDesktopServices", FakeDesktop)
    btn = w.findChild(QPushButton, "updateBtn")
    assert btn is not None and "查看更新" in btn.text()
    btn.click()
    assert opened and "github.com/hm-yep/L-Agent/releases" in opened[0]


def test_exit_is_still_reachable_from_pet_and_tray(fw_and_window):
    """菜单栏撤掉后「退出」不能跟着消失：桌宠右键与托盘都还留着入口。"""
    _fw, w, _path = fw_and_window
    pet = Path("ui/pet_window.py").read_text(encoding="utf-8")
    tray = Path("ui/ui_manager.py").read_text(encoding="utf-8")
    assert 'add_row("退出", "x", self.quit_app, danger=True)' in pet
    assert "quit_requested.connect(self.quit_app)" in pet
    assert "exit_requested" in tray


def test_pet_menu_is_a_card_synced_with_workspace_nav(fw_and_window):
    """右键菜单是自绘浮层卡（ui/pet_menu.py），分组与工作台左导航对齐。

    原生 QMenu 是灰底、无图标、14 项平铺的一张白纸，贴在桌面上像系统设置
    的残留；这里要求它彻底消失，并且「工作台 / 快捷 / 工具」三组里的页面
    入口要和工作台左导航指向同一份 PAGE_DEFS。
    """
    from PyQt5.QtCore import QPoint
    from ui.pet_menu import PetMenu
    from ui.workspace_window import HIDDEN_IN_NAV, PAGE_DEFS, WorkspaceWindow

    root = Path(__file__).resolve().parent.parent
    pet = (root / "ui" / "pet_window.py").read_text(encoding="utf-8")
    menu_src = (root / "ui" / "pet_menu.py").read_text(encoding="utf-8")
    theme_src = (root / "ui" / "theme.py").read_text(encoding="utf-8")

    # 不再有任何原生菜单控件；样式仍只允许写在 ui/theme.py
    assert "QMenu" not in pet and "QAction" not in pet
    assert "QMenu(" not in menu_src and "setStyleSheet(" not in menu_src
    for name in ("#petMenu", "#petMenuRow", "#petMenuPrimary",
                 "#petMenuSection", "#petMenuDanger"):
        assert name in theme_src, name

    # 左导航里露出来的每一页，右键菜单都有同名入口，而且都直接落到工作台那一页
    # （桌宠不再为「自我进化」另弹一个简化对话框：同一功能两套界面就是不同步）
    nav_keys = [k for _s, keys in WorkspaceWindow.NAV_SECTIONS for k in keys]
    for key, title, _hint in PAGE_DEFS:
        if key in HIDDEN_IN_NAV:
            continue
        assert key in nav_keys
        assert '_open_workspace_page("%s")' % key in pet, key
    assert '"关于与设置"' in pet
    assert "_show_evolution" not in pet, "自我进化只在工作台一处实现"
    # 两个入口摆在一起看不出差别：菜单分组名与工作台 NAV_SECTIONS 一字不差，
    # 也不再有多出来的「快捷 / 工具」组（撤销、待办等由凌零自己做）
    for section, _keys in WorkspaceWindow.NAV_SECTIONS:
        assert 'add_section("%s")' % section in pet, section
    assert 'add_section("工作台")' not in pet
    assert 'add_section("快捷")' not in pet
    assert 'add_section("工具")' not in pet
    # 「修改文件」并进聊天框：菜单里不再单列，输入条选到 PPT/Word 直接进入修改
    assert "修改文件（PPT/Word）" not in pet
    assert "_pick_doc_to_edit" not in pet
    dlg_src = (root / "ui" / "input_dialog.py").read_text(encoding="utf-8")
    assert "document_picked" in dlg_src and "DOC_EDIT_EXTS" in dlg_src
    # 主操作与底部收口
    assert 'add_primary("打开工作台"' in pet
    assert 'add_row("设置", "settings", self.show_settings)' in pet

    # 真弹一次：从屏幕右下角弹出时要自动向上翻，整卡落在可视区内
    screen = QApplication.primaryScreen().availableGeometry()
    fired = []
    menu = PetMenu()
    menu.add_brand("凌零", "桌面 AI 数字员工")
    menu.add_primary("打开工作台", "maximize", lambda: fired.append("primary"))
    menu.add_section("工作台")
    row = menu.add_row("对话", "chat", lambda: fired.append("chat"))
    menu.popup_at(screen.bottomRight() - QPoint(10, 10))
    geo = menu.geometry()
    assert screen.contains(geo), (geo, screen)
    assert menu.isVisible()
    row.click()                       # 点一行：先收起浮层，再执行回调
    assert fired == ["chat"]
    assert not menu.isVisible()
    menu.close()


def test_tool_menu_is_gone_and_agent_owns_those_actions(fw_and_window):
    """撤销/待办/提醒/工作流/日志不该让用户手动点：界面不再有「工具」菜单。

    这些应当内化为凌零的本能——用户说「撤销」「我的待办」它就自己去做。
    """
    _fw, w, _path = fw_and_window
    assert not hasattr(w, "_tool_btn")
    texts = [b.text().strip() for b in w.findChildren(QPushButton)]
    assert "工具" not in texts
    assert not hasattr(w, "shortcut_requested")

    pet = Path("ui/pet_window.py").read_text(encoding="utf-8")
    assert "_on_workspace_shortcut" not in pet
    assert "shortcut_requested" not in pet

    # 动作本身还在：模型能自己调，所以只是撤掉手动入口，不是删能力
    from framework.action_registry import ACTION_SPECS
    for name in ("undo_last", "todo_list", "todo_add", "remind",
                 "run_workflow", "work_log"):
        assert name in ACTION_SPECS, name


def test_about_page_describes_only_real_controls(fw_and_window):
    _fw, w, _path = fw_and_window
    w.switch_page(page_index("about"))
    text = w.help_text()
    assert "新建对话" in text and "查看更新" in text
    assert "退出程序" in text
    assert "加号按钮" not in text
    assert "分支 / 访问级别" not in text
    assert "@ 引用桌面文件" not in text
    # 说明书不再当整页正文；能力已全部默认开启，说明里也不该再让人去找开关
    assert "能力默认全开" in text
    assert "六个能力开关" not in text


def test_about_page_has_no_capability_switches(fw_and_window):
    """「关于与设置」只讲版本、数据与隐私：六个能力默认常开，没开关可点。

    以前这里是六枚真按钮，用户得先来这里把功能一个个打开才能用；
    现在能力常开（见 framework/config.py 的 apply_user_settings），
    界面上就不该再留一排点了才会生效的开关。
    """
    from PyQt5.QtWidgets import QLabel
    from framework import config as cfg
    _fw, w, _path = fw_and_window
    w.switch_page(page_index("about"))
    assert not [b for b in w.findChildren(QPushButton)
                if b.objectName() == "switchToggle"]
    assert not [c for c in w.findChildren(QLabel)
                if c.text().strip() in ("开启", "关闭")]
    # 六个能力在 config 里就是常开，不依赖界面点过什么
    for attr in cfg.CAPABILITY_KEYS:
        assert getattr(cfg, attr) is True, attr


def test_about_page_refresh_reads_data_dir_and_trace(fw_and_window):
    """关于页刷新时现读：数据目录、轨迹摘要、本机授权条数都要是真数据。"""
    from framework.utils import app_data_dir
    _fw, w, _path = fw_and_window
    w.switch_page(page_index("about"))
    w._refresh_about()
    assert w._data_dir_label.text() == app_data_dir()
    assert w._trace_summary_label.text()
    assert w._grant_note.text()


def test_switch_changes_behavior_without_restart(
        fw_and_window, tmp_path, monkeypatch):
    """开关两头都要真的管用：打开当场建子系统，关掉当场撤掉。

    调用点有的只看 config.X，有的只看对象在不在（_traj_event、联网偏好的闸门）。
    只翻标志不撤对象，「关闭」这一半就还是摆设。
    """
    from framework import config as cfg
    fw, _w, _path = fw_and_window
    monkeypatch.setattr(cfg, "_user_settings_path",
                        lambda: str(tmp_path / "user_settings.json"))
    old_store, old_flag = fw.trajectory, cfg.TRAJECTORY_ENABLED
    try:
        fw.trajectory = None
        monkeypatch.setattr(cfg, "TRAJECTORY_ENABLED", False)
        ok, _note = fw.set_capability("TRAJECTORY_ENABLED", True)
        assert ok is True
        assert fw.trajectory is not None, "开关打开后没把轨迹子系统建起来"

        ok, _note = fw.set_capability("TRAJECTORY_ENABLED", False)
        assert ok is True
        assert fw.trajectory is None, "关掉后对象还在，写轨迹的代码会继续跑"
        assert fw._traj_event("turn_start", text="x") is None
    finally:
        fw.trajectory, cfg.TRAJECTORY_ENABLED = old_store, old_flag


def test_switch_rolls_back_when_saving_fails(
        fw_and_window, tmp_path, monkeypatch):
    """写盘失败要说「没存上」并把标志退回原值，不能报假成功。"""
    from framework import config as cfg
    fw, _w, _path = fw_and_window
    monkeypatch.setattr(cfg, "PLAN_DAG_ENABLED", True)
    monkeypatch.setattr(cfg, "save_user_settings", lambda **kw: False)
    ok, note = fw.set_capability("PLAN_DAG_ENABLED", False)
    assert ok is False
    assert cfg.PLAN_DAG_ENABLED is True, "没存上还留着新值，界面就在骗人"
    assert "没写进" in note

    # 带子系统的开关也一样：写盘失败要把撤掉的对象放回去
    # Framework 是单例，轨迹对象换过就要还原，否则污染后面的用例
    sentinel = object()
    real_store, real_flag = fw.trajectory, cfg.TRAJECTORY_ENABLED
    fw.trajectory = sentinel
    monkeypatch.setattr(cfg, "TRAJECTORY_ENABLED", True)
    try:
        ok, _note = fw.set_capability("TRAJECTORY_ENABLED", False)
        assert ok is False
        assert fw.trajectory is sentinel, "没存上却把轨迹对象撤了，等于偷偷改了行为"
        assert cfg.TRAJECTORY_ENABLED is True
    finally:
        fw.trajectory, cfg.TRAJECTORY_ENABLED = real_store, real_flag


def test_capability_flags_stay_on_even_if_settings_say_off(
        tmp_path, monkeypatch):
    """老设置文件里存过 false 也要一律常开：界面上已经没有开关可点回来。"""
    from framework import config as cfg
    monkeypatch.setattr(cfg, "_user_settings_path",
                        lambda: str(tmp_path / "user_settings.json"))
    for name in ("USE_REAL_AI", "DEEPSEEK_API_KEY"):
        monkeypatch.setattr(cfg, name, getattr(cfg, name))  # 测完还原
    cfg.save_user_settings(
        trajectory_enabled=False, preference_learning=False,
        preference_llm=False, evolution_enabled=False,
        plan_dag_enabled=False, effect_spec_strict=False)
    for attr in cfg.CAPABILITY_KEYS:
        monkeypatch.setattr(cfg, attr, False)
    cfg.apply_user_settings()
    for attr in cfg.CAPABILITY_KEYS:
        assert getattr(cfg, attr) is True, attr


def test_preview_input_has_no_unwired_buttons(fw_and_window):
    from pathlib import Path
    from ui.input_dialog import InputDialog
    assert "set_aux_buttons_visible(False)" in Path(
        "ui/preview_window.py").read_text(encoding="utf-8")
    dlg = InputDialog()
    assert dlg._history_btn.isVisibleTo(dlg)
    dlg.set_aux_buttons_visible(False)
    assert not dlg._history_btn.isVisibleTo(dlg)
    assert not dlg._workspace_btn.isVisibleTo(dlg)


def test_info_card_title_is_never_crushed_by_a_short_path():
    """卡片宽度要同时容得下标题行。

    上一版只按路径算宽：路径短、文件名长时，157px 的标题被压成 17px 一条缝。
    """
    from ui.ui_manager import InfoCardWidget
    card = InfoCardWidget()
    title = "周报_2026-11-17.docx"
    card.show_card(title, r"C:\Users\me\Desktop\周报_2026-11-17.docx", "24 KB")
    card._title.ensurePolished()
    need = card._title.fontMetrics().horizontalAdvance(title)
    assert card._title.contentsRect().width() >= need, (
        "标题需要 %dpx，只给到 %dpx" % (
            need, card._title.contentsRect().width()))
    card.close()


def test_bare_qwidget_windows_are_named_for_the_window_background():
    """预览台是裸 QWidget 顶层窗口：不在样式表里点名，它退回系统浅灰底，
    深色控件配浅字（复选框文字、滑块旁标签）会直接看不见。"""
    from pathlib import Path
    from ui import theme
    qss = theme.build_qss(theme.DARK)
    assert "QWidget#previewWindow" in qss
    src = Path("ui/preview_window.py").read_text(encoding="utf-8")
    assert 'setObjectName("previewWindow")' in src


def test_styles_have_one_source_only():
    """样式表只允许挂在 QApplication 上（ui/theme.py 拼出来的那一套）。

    控件自己 setStyleSheet 就是又开一套调色板：改版前仓库里同时存在
    _QSSTEMPLATE、style.qss、预览台内联三段，谁也不认谁，改一处花一处。
    """
    import re
    from pathlib import Path
    offenders = {p.name for p in Path("ui").glob("*.py")
                 if re.search(r"\.setStyleSheet\(",
                              p.read_text(encoding="utf-8"))}
    assert offenders == {"theme.py"}, "这些控件还在自己写样式: %s" % offenders


def test_grants_page_is_gone_but_revoke_still_works(fw_and_window, tmp_path,
                                                    monkeypatch):
    """「本机访问」页撤掉了（没必要摆给人看），撤销授权的能力还在。

    页面只是入口：真正决定能不能读的还是 grant_service，撤销后同一路径
    必须重新弹卡，这条链不受界面删页影响。
    """
    from framework import path_guard
    fw, w, _path = fw_and_window
    assert "grants" not in [p[0] for p in PAGE_DEFS]
    assert not hasattr(w, "_build_grants_page")

    monkeypatch.setattr(path_guard, "allowed_roots", lambda: [])
    target = tmp_path / "资料.txt"
    target.write_text("x", encoding="utf-8")
    fw.revoke_grants()
    fw.grant_service.store.add("tree", str(tmp_path))
    assert fw.grant_service.check(str(target))[0] == "allow"

    # 撤销入口挪到关于页那张卡上：一个按钮，不再是整页
    w.switch_page(page_index("about"))
    assert "1 条" in w._grant_note.text()
    btn = next(b for b in w.findChildren(QPushButton)
               if "撤销全部本机访问" in b.text())
    btn.click()
    # 撤销后同一路径重回「要授权」，否则撤销就是摆设
    assert fw.grant_service.check(str(target))[0] == "grant"


def test_evolve_memory_export_and_import_roundtrip(fw_and_window, tmp_path):
    """导出再导入：换电脑继承记忆，重复导入不翻倍。"""
    fw, w, _path = fw_and_window
    fw.memory.remember_fact("我养了一只猫")
    fw.prefs.observe("我喜欢深色 PPT")
    path = str(tmp_path / "记忆.json")

    counts = evolve_memory.dump_to(path, fw)
    assert counts["facts"] == 1 and counts["preferences"] >= 1

    # 清空本机记忆再导入，等于「换了一台电脑」
    fw.memory.facts.clear()
    fw.prefs.clear()
    added = evolve_memory.load_to(path, fw)
    assert added["facts"] == 1 and added["preferences"] >= 1
    assert "我养了一只猫" in fw.memory.facts
    assert fw.prefs.get("doc_theme") is not None

    # 同一份文件再导一次：已有同样结论，不重复累加命中
    again = evolve_memory.load_to(path, fw)
    assert again["facts"] == 0 and again["preferences"] == 0


def test_evolve_page_buttons_are_wired(fw_and_window, tmp_path, monkeypatch):
    """页面上的「导出记忆… / 导入记忆…」真能落盘、真能读回，不是摆设。"""
    fw, w, _path = fw_and_window
    target = tmp_path / "凌零记忆.json"
    fw.memory.remember_fact("我住在杭州")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a, **k: (str(target), "凌零记忆 (*.json)"))
    w._export_memory()
    assert target.exists()
    assert evolve_memory.read_file(str(target))["facts"] == ["我住在杭州"]

    fw.memory.facts.clear()
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        lambda *a, **k: (str(target), "凌零记忆 (*.json)"))
    w._import_memory()
    assert "我住在杭州" in fw.memory.facts
    assert "已导入" in w._feedback.text()


def test_import_rejects_files_that_are_not_our_memory(fw_and_window, tmp_path,
                                                      monkeypatch):
    """选错文件时给一句人话，而不是把别人的 JSON 塞进记忆。"""
    fw, w, _path = fw_and_window
    bad = tmp_path / "别人的.json"
    bad.write_text('{"hello": 1}', encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        lambda *a, **k: (str(bad), ""))
    before = len(fw.memory.facts)
    w._import_memory()
    assert len(fw.memory.facts) == before
    assert "导入失败" in w._feedback.text()


def test_chat_page_shows_read_evidence_card(fw_and_window, monkeypatch):
    """不能只说「读完了」：页数/截断/跳过要能在对话页看见。"""
    fw, w, _path = fw_and_window
    monkeypatch.setattr(w, "_read_log", lambda: [{
        "name": "报告.pdf", "kind": "pdf", "pages": 3, "chars": 1200,
        "note": "只读了前 3 页", "skipped": ["第 4 页起"],
    }])
    w._refresh_chat()
    cards = [lab.text() for lab in w._chat_list.findChildren(QLabel)
             if lab.objectName() == "grantEvidenceCard"]
    assert cards
    assert "读了 3 页" in cards[0] and "截到 1200 字" in cards[0]
    assert "跳过" in cards[0]


def test_float_cards_use_stroke_icons_only():
    """浮层卡不能回退到彩色 emoji：图标统一由 ui/icons.py 线框渲染。"""
    root = Path(__file__).resolve().parent.parent
    grant_src = (root / "ui" / "grant_card.py").read_text(encoding="utf-8")
    pet_src = (root / "ui" / "pet_window.py").read_text(encoding="utf-8")
    for ch in ("🔓", "⏱", "🔐"):
        assert ch not in grant_src
    for ch in ("🚀", "🗑", "🧹", "📂", "📄"):
        assert ch not in pet_src

    for name in ("unlock", "timer", "clipboard", "check-circle", "robot",
                 "folder", "file-text", "trash", "x-circle", "play", "x"):
        assert not icons.icon(name, "#E8EBF0", 17).isNull(), name

    card = GrantCard()
    assert not card._title_icon.pixmap().isNull()
    assert not card._countdown_icon.pixmap().isNull()


def test_operation_rows_and_placeholder_expose_new_capability(fw_and_window):
    fw, w, _path = fw_and_window
    joined = "".join(OPERATION_ROWS)
    assert "只读这一个" in joined and "允许整个文件夹" in joined
    assert "重启后失效" in joined and "自我进化" in joined
    # 占位文案要让人发现「能读本机文件」。以前靠一句「试试读一下 D:/资料/报告.pdf」
    # 教手打路径；现在入口是左边那个选文件按钮，文案就得指向按钮，
    # 否则用户永远猜不到那儿能点。
    hint = w._chat_input.placeholderText()
    assert "选文件" in hint or "文件夹" in hint, hint


def test_web_view_embeds_same_url_as_browser(fw_and_window):
    """内置网页不是另做一套：地址就是浏览器访问的那一个。

    它是对话页右侧的一块面板（默认收起），不再有独立页面与视图栈。
    """
    from framework.api_service import API_BASE

    fw, w, _path = fw_and_window
    assert w._web_base == API_BASE
    assert w._web_panel is not None
    assert w._web_open is False, "默认收起，不占对话宽度"
    # 构造窗口时不该为一个没展开的面板拉起浏览器内核或后台服务
    assert w._web_view is None and w._web_ready is False


def test_web_view_degrades_without_webengine(fw_and_window, monkeypatch):
    """没装 PyQtWebEngine 时给说明，不让整个工作台起不来。"""
    import builtins
    fw, w, _path = fw_and_window
    w.switch_page(page_index("chat"))
    w._toggle_web_panel(True)
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "PyQt5.QtWebEngineWidgets":
            raise ImportError("simulated missing PyQtWebEngine")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    # 重置懒加载标记，强制再走一次失败路径
    w._web_ready = False
    w._refresh_web()
    assert w._web_view is None
    assert "PyQtWebEngine" in w._web_placeholder.text()
    assert w._stack.count() == len(PAGE_DEFS)   # 其余页面不受影响


def test_web_view_start_button_is_wired(fw_and_window):
    """没起服务时给的是真能点的启动按钮，不是一句空话。"""
    fw, w, _path = fw_and_window
    w.switch_page(page_index("chat"))
    w._toggle_web_panel(True)
    # 探测服务是否起来的网络调用打桩：当作没起
    import framework.api_service as api_service
    real_alive = api_service.api_alive
    api_service.api_alive = lambda *a, **k: False
    try:
        w._web_ready = False
        w._refresh_web()
        # WebEngine 在本机可用时，服务没起应显示启动按钮
        if w._web_view is None and "PyQtWebEngine" not in w._web_placeholder.text():
            assert w._web_start_btn.isVisible()
            assert w._web_start_btn.text().strip() == "启动本地服务"
    finally:
        api_service.api_alive = real_alive


def test_web_page_theme_follows_workspace(fw_and_window):
    """工作台换肤时把主题带给内嵌网页，避免两套颜色打架。"""
    fw, w, _path = fw_and_window
    calls = []
    w._web_view = type("FakeView", (), {
        "page": lambda self: type("FakePage", (), {
            "runJavaScript": staticmethod(lambda js: calls.append(js))
        })(),
    })()
    w._apply_theme("light")
    assert calls and "setAttribute('data-theme','light')" in calls[-1]
    w._apply_theme("dark")
    assert "setAttribute('data-theme','dark')" in calls[-1]


def test_llm_preference_extraction_is_skipped_without_api_key(
        fw_and_window, monkeypatch):
    """没配 Key 时连轮次计数都不该走，更不许偷偷发请求。"""
    from framework import config
    fw, _w, _path = fw_and_window
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(fw, "_pref_turn_seq", 0)
    fw._maybe_llm_preferences()
    assert fw._pref_turn_seq == 0


def test_llm_preference_extraction_counts_turns_and_skips_when_busy(
        fw_and_window, monkeypatch):
    """每 3 轮才投一次；已有请求在途时不许再起一个。"""
    from framework import config
    fw, _w, _path = fw_and_window
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(config, "PREFERENCE_LLM", True)
    monkeypatch.setattr(config, "PREFERENCE_LLM_EVERY", 3)
    monkeypatch.setattr(fw, "_pref_turn_seq", 0)
    monkeypatch.setattr(fw, "_pref_llm_busy", True)   # 假装有一个在途
    for _ in range(3):
        fw._maybe_llm_preferences()
    assert fw._pref_turn_seq == 3
    assert fw._pref_llm_busy is True       # 没有被第二次启动顶掉


def test_thinking_bubble_shows_and_hides(fw_and_window):
    """等待回复时对话流里要有「正在思考」占位气泡，且不会叠加。"""
    _fw, w, _path = fw_and_window
    w.switch_page(0)
    baseline = w._chat_layout.count()
    assert w._thinking_row is None

    w._show_thinking()
    assert w._thinking_row is not None
    assert w._thinking_label.text().startswith("正在思考")
    assert w._chat_layout.count() == baseline + 1

    w._show_thinking()                     # 重复调用不叠加
    assert w._chat_layout.count() == baseline + 1

    w._hide_thinking()
    assert w._thinking_row is None
    assert w._chat_layout.count() == baseline


def test_refresh_keeps_thinking_bubble_until_reply_arrives(fw_and_window):
    """等待期间刷新（切页等）占位要还在；回复落进历史后一起收掉。"""
    fw, w, _path = fw_and_window
    w.switch_page(0)
    w._awaiting_reply = True
    w._refresh_chat()
    assert w._thinking_row is not None

    fw.memory.history.append({"role": "assistant", "content": "好的",
                              "ts": 0, "meta": {}})
    w._refresh_chat()
    assert w._thinking_row is None
    assert w._awaiting_reply is False


def test_agent_steps_render_in_thinking_bubble(fw_and_window):
    """框架推送的处理阶段要逐步挂在思考气泡里，最新一步高亮。

    每一步现在是「主文字 + 弱化细节」两行标签，所以不能按布局项数数步骤，
    要按 stepStage / stepStageLive 这两类主文字标签来数。
    """
    _fw, w, _path = fw_and_window
    w.switch_page(0)
    w._show_thinking()
    w._on_agent_step("理解需求", "正在分析")
    w._on_agent_step("规划动作", "模型正在生成动作序列")
    assert len(w._turn_steps) == 2

    box = w._thinking_steps_box
    labels = [box.itemAt(i).widget() for i in range(box.count())]
    stage_rows = [lab for lab in labels
                  if lab is not None
                  and lab.objectName() in ("stepStage", "stepStageLive")]
    assert len(stage_rows) == 2
    assert "理解需求" in stage_rows[0].text()
    assert stage_rows[0].objectName() == "stepStage"
    assert "规划动作" in stage_rows[1].text()
    assert stage_rows[1].objectName() == "stepStageLive"   # 最新一步高亮
    # 细节作为独立弱化行跟在主文字后面
    details = [lab.text() for lab in labels
               if lab is not None and lab.objectName() == "stepDetail"]
    assert details == ["正在分析", "模型正在生成动作序列"]
    w._hide_thinking()


def test_framework_emits_step_signal(fw_and_window):
    """框架层要能把处理阶段通过信号推给界面。"""
    fw, _w, _path = fw_and_window
    seen = []
    fw.step_changed.connect(lambda stage, detail: seen.append((stage, detail)))
    fw._emit_step("理解需求", "正在分析")
    assert seen == [("理解需求", "正在分析")]


def test_step_card_head_summarizes_what_was_done(fw_and_window):
    """折叠头要像主流 Agent：除了步数，还写清这一轮做了什么。"""
    from ui.workspace_window import _StepCard
    card = _StepCard([
        {"stage": "理解需求", "detail": "正在分析你的指令"},
        {"stage": "解析动作", "detail": "得到 2 个动作：读取资料、生成文档"},
        {"stage": "执行动作", "detail": "读取资料 · 《简历.pdf》"},
        {"stage": "执行动作", "detail": "生成文档 · PDF《含金量分析》"},
        {"stage": "执行动作", "detail": "生成文档 · WORD《润色版》"},
    ])
    head = card._toggle.text()
    assert "思考过程 · 5 步" in head
    # 汇总按「动词 + 量词」合并计数，不是「执行了 3 步」
    assert "读取 1 份资料" in head and "生成 2 份文档" in head
    # 真的排一次版再画出来：标签叠在一起/绘制异常都会在这里露出来
    card.resize(420, 220)
    assert not card.grab().isNull()


def test_intake_step_reports_real_input_shape(fw_and_window):
    """「理解需求」要写这一轮真实的输入构成，不能永远一句占位话。"""
    fw, _w, _path = fw_and_window
    detail = fw._intake_detail('看下这个简历\n读一下 "C:/Users/x/简历.pdf"',
                               "喜欢简洁\n回复用中文\n")
    assert "指令" in detail and "字" in detail
    assert "附件 1 份" in detail and "简历.pdf" in detail
    assert "相关记忆 2 条" in detail
    # 没有附件、没有记忆时只报字数，不编造「正在分析你的指令」
    plain = fw._intake_detail("你好", "")
    assert "附件" not in plain and "记忆" not in plain


def test_model_reasoning_lands_in_thinking_steps(fw_and_window):
    """推理模型给了 reasoning_content，就把它当思考内容展示出来。"""
    fw, w, _path = fw_and_window

    class _FakeWorker:
        reasoning_text = ("用户贴了简历路径，先把文件读出来，"
                          "再按他要的「含金量」给结论。")

    seen = []
    fw.step_changed.connect(lambda stage, detail: seen.append((stage, detail)))
    fw._turn_steps = []
    fw._reply_parts = []
    fw._current_user_text = ""
    fw._ai_worker = _FakeWorker()
    try:
        fw._on_ai_finished_inner([])
    finally:
        fw._ai_worker = None
        fw._busy = False
        fw._action_queue = []
    stages = [stage for stage, _d in seen]
    assert "模型思考" in stages
    think = dict(seen)["模型思考"]
    assert "简历" in think and len(think) <= 800


def test_reasoning_digest_reads_as_bullets(fw_and_window):
    """几千字的推理正文要压成几行短句，而不是一大坨密排字。"""
    fw, _w, _path = fw_and_window
    long_text = ("用户要判断简历含金量。先读文件，再看奖项那一栏。"
                 + "很长的推理内容。" * 200)
    digest = fw._reasoning_digest(long_text)
    assert digest.startswith("· ")
    assert "\n\n" not in digest
    assert len(digest.splitlines()) <= 6      # 正文最多 5 行 + 一行省略说明
    assert "推理共" in digest                  # 交代清楚省略了多少字


def test_step_card_detail_is_not_clipped(fw_and_window):
    """长推理段落要多高给多高：以前只来得及给两行，最后一行被切掉。"""
    from ui.workspace_window import _StepCard, _wrapped_text_height

    long_detail = ("· 用户反复问奖项证书是否含金量，但我读到的简历里"
                   "奖项那一栏是空的。\n"
                   "· 系统提示检索已完成，资料里只有简历内容，没有奖项文字。\n"
                   + "· 这一段是额外的推理，用来把卡片撑到必须换行的高度。\n" * 6)
    card = _StepCard([{"stage": "模型思考", "detail": long_detail}])
    card.resize(520, 300)
    card.show()
    QApplication.processEvents()      # 让 showEvent 里排的补量跑掉（真实有事件循环）
    label = card._row_meta[0]["sub"]
    # 可用文本宽 = 卡片宽 - 卡片边距(12+12) - stepDetail 的 padding-left(14)
    # 用标签里真正存下的文字来量（QLabel 会吃掉结尾换行，用原始串会多算一行）
    need = _wrapped_text_height(label.font(), label.text(), 520 - 24 - 14)
    assert label.height() >= need, "细节行高度不足，最后几行会被裁掉"
    card.hide()


def test_step_can_be_clicked_to_see_full_reasoning(fw_and_window):
    """每一步都能点：模型思考点开是完整推理，再点收回来。"""
    from ui.workspace_window import _StepCard

    digest = "· 用户问奖项那一栏。"
    full = ("· 用户问奖项那一栏。\n· 我读到的简历里那一栏是空的。\n"
            "· 资料里没有奖项文字，不能编造，应该要原文。")
    card = _StepCard([{"stage": "模型思考", "detail": digest, "full": full}])
    card.resize(520, 300)
    card.show()
    QApplication.processEvents()
    meta = card._row_meta[0]
    # 有全文才给「展开」的提示，否则用户根本不知道这里能点
    assert "展开全文" in meta["head"].text()
    meta["head"].clicked.emit()
    assert card._row_meta[0]["sub"].text() == full
    assert "收起" in card._row_meta[0]["head"].text()
    card._row_meta[0]["head"].clicked.emit()
    assert card._row_meta[0]["sub"].text() == digest
    card.hide()


def test_reasoning_full_is_stored_for_expand(fw_and_window):
    """框架要把完整推理存进步骤里，界面才有「全文」可展开。"""
    fw, _w, _path = fw_and_window

    class _FakeWorker:
        reasoning_text = "想了一件事。" * 60      # 比摘要长得多

    fw._turn_steps = []
    fw._reply_parts = []
    fw._current_user_text = ""
    fw._ai_worker = _FakeWorker()
    try:
        fw._on_ai_finished_inner([])
    finally:
        fw._ai_worker = None
        fw._busy = False
        fw._action_queue = []
    step = [s for s in fw._turn_steps if s.get("stage") == "模型思考"][0]
    assert len(step["full"]) > len(step["detail"])
    assert step["full"].count("想了一件事") > step["detail"].count("想了一件事")


def test_composer_right_click_can_paste_files(fw_and_window, tmp_path):
    """右键菜单的「粘贴」要真能接住文件：默认菜单那条只认纯文本。"""
    _fw, w, _path = fw_and_window
    # 菜单策略必须是自定义的，否则右键弹的还是 Qt 那条没用的默认菜单
    assert w._chat_input.contextMenuPolicy() == Qt.CustomContextMenu
    assert w._composer.contextMenuPolicy() == Qt.CustomContextMenu

    sample = tmp_path / "需求.md"
    sample.write_text("# 需求", encoding="utf-8")
    QApplication.clipboard().setMimeData(_file_mime(sample))
    try:
        assert w._paste_clipboard() is True
        assert os.path.normpath(str(sample)) in [
            os.path.normpath(p) for p in w._attached_files]
    finally:
        QApplication.clipboard().clear()


def test_composer_right_click_pastes_plain_text_into_input(fw_and_window):
    """剪贴板是纯文字时，右键「粘贴」照旧把字插进输入框。"""
    _fw, w, _path = fw_and_window
    w._chat_input.clear()
    mime = QMimeData()
    mime.setText("帮我写周报")
    QApplication.clipboard().setMimeData(mime)
    try:
        assert w._paste_clipboard() is False      # 不是文件，交给文字粘贴
        w._paste_here()
        assert w._chat_input.text() == "帮我写周报"
    finally:
        QApplication.clipboard().clear()
        w._chat_input.clear()


def test_user_bubble_hides_raw_file_paths(fw_and_window):
    """附件指令在聊天框里只显示文件名，不再把整串路径糊在气泡里。"""
    from ui.workspace_window import _pretty_user_text
    text = '看下这个简历的含金量\n读一下 "C:/Users/Wang zhi de/Desktop/简历.pdf"'
    shown = _pretty_user_text(text)
    assert "C:/Users" not in shown
    assert "附件 · 简历.pdf" in shown
    assert "看下这个简历的含金量" in shown

    _fw, w, _path = fw_and_window
    w.switch_page(page_index("chat"))
    w._add_bubble("user", text, time.time())
    bubbles = [lab.text() for lab in w.findChildren(QLabel)
               if lab.objectName() == "bubbleMe"]
    assert bubbles and "C:/Users" not in bubbles[-1]
    assert "附件 · 简历.pdf" in bubbles[-1]


def test_memory_type_column_is_a_tag_card(fw_and_window):
    """自我进化里类型列是圆角标签卡片，不再只是带颜色的字。"""
    from ui.workspace_window import _TagDelegate
    fw, w, _path = fw_and_window
    w.switch_page(page_index("evolve"))
    assert isinstance(w._memory_table.itemDelegateForColumn(0), _TagDelegate)
    # 有内容时真的画一遍：圆角标签的绘制异常不能等到用户打开页面才发现
    fw.memory.facts = ["测试记忆：每周五要交周报"]
    w._refresh_evolve()
    assert w._memory_table.rowCount() == 1
    assert not w._memory_table.grab().isNull()


def test_conversations_are_isolated_and_deletable(fw_and_window):
    """多会话：各存各的消息，切回来记录还在，删当前只删这一条。"""
    fw, _w, _path = fw_and_window
    memory = fw.memory
    first = memory.new_session()
    memory.add("user", "第一个话题：周报模板")
    second = memory.new_session()
    assert memory.current_session_id() == second
    assert memory.history == []
    memory.add("user", "第二个话题：简历分析")

    assert memory.switch_session(first)
    assert [m["content"] for m in memory.history] == ["第一个话题：周报模板"]
    titles = [s["title"] for s in memory.sessions()]
    assert any(t.startswith("第一个话题") for t in titles)
    assert any(t.startswith("第二个话题") for t in titles)

    assert memory.delete_session(first)
    assert memory.current_session_id() == second
    assert [m["content"] for m in memory.history] == ["第二个话题：简历分析"]


def test_conversation_bar_can_new_switch_and_delete(fw_and_window, monkeypatch):
    """对话页顶部：对话 1/2/3 标签、新建、删除当前三个入口都在。"""
    fw, w, _path = fw_and_window
    w.switch_page(page_index("chat"))
    fw.memory.new_session()
    w._refresh_conv_bar()
    labels = [b.text() for b in w._conv_strip.findChildren(QPushButton)]
    assert labels and labels[0].startswith("对话 1")
    assert w._conv_new_btn.text() == "新建对话"
    assert w._conv_del_btn.text() == "删除当前"

    fw.memory.add("user", "先聊一句再开新对话")
    w._refresh_chat()
    before = fw.memory.current_session_id()
    w._new_conversation()
    assert fw.memory.current_session_id() != before
    assert len(w._conv_strip.findChildren(QPushButton)) == len(
        fw.memory.sessions())

    fw.memory.add("user", "要删掉的这句话")
    monkeypatch.setattr(w, "_confirm_delete_conversation",
                        lambda *a, **k: True)
    w._delete_conversation()
    assert "要删掉的这句话" not in [
        m.get("content") for m in fw.memory.history]


def test_confirm_dialog_is_themed_and_speaks_chinese(fw_and_window):
    """确认弹框走应用主题（卡片 + 中文按钮），不再是系统白底 Yes/No。"""
    from ui.workspace_window import _ConfirmDialog
    _fw, w, _path = fw_and_window
    dlg = _ConfirmDialog(
        w, "删除当前对话", "这条对话的记录会被删掉；其它对话不受影响。",
        item_title="对话 1 · 简历分析", item_note="4 条消息 · 删除后无法恢复",
        ok_text="删除这条对话")
    assert dlg.objectName() == "confirmDialog"
    texts = [b.text() for b in dlg.findChildren(QPushButton)]
    assert texts == ["取消", "删除这条对话"]
    ok = [b for b in dlg.findChildren(QPushButton)
          if b.text() == "删除这条对话"][0]
    assert ok.property("role") == "danger"
    assert not dlg.grab().isNull()
    dlg.close()


def test_followup_scheduling_is_not_recursive(fw_and_window, monkeypatch):
    """排跟进轮只能排一次：以前把 singleShot 也换成了自调用，直接递归爆栈。

    后果很隐蔽：read_doc 抛 RecursionError 被当成「动作异常，已跳过」，
    跟进回答永远不来，工作台只能等 3 分钟再报「回复超时」。
    """
    fw, _w, _path = fw_and_window
    calls = []
    monkeypatch.setattr(fw, "_search_followup", lambda: calls.append(1))
    fw._schedule_followup()
    for _ in range(100):
        QApplication.processEvents()
        if calls:
            break
        time.sleep(0.02)
    assert calls == [1], "跟进轮没排上或多排了"


def test_ai_failure_lands_in_chat_so_thinking_stops(fw_and_window):
    """模型失败也要在对话里留一条：工作台据此收掉「正在思考」。"""
    fw, _w, _path = fw_and_window
    fw.memory.history = []
    fw._begin_turn("讲个笑话")
    fw._on_ai_failed("请求超时")
    assert fw.memory.history
    assert fw.memory.history[-1]["role"] == "assistant"
    assert "请求超时" in fw.memory.history[-1]["content"]


def test_read_image_without_vision_key_explains_in_chat(
        fw_and_window, monkeypatch, tmp_path):
    """没配视觉 Key 时要在对话里说清原因，不能让工作台停在「稍等片刻」。"""
    fw, _w, _path = fw_and_window
    monkeypatch.setattr(config, "VISION_API_KEY", "")
    png = tmp_path / "屏幕截图 2026.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
    fw.memory.history = []
    fw._begin_turn('这图里是什么\n读一下 "%s"' % png)
    fw._reply_parts = ["这就读，图片要交给视觉模型过一遍，稍等片刻。"]
    fw._action_queue = []
    fw._do_read_image(str(png))
    for _ in range(40):
        QApplication.processEvents()
        if fw.memory.history:
            break
        time.sleep(0.02)
    replies = [m.get("content", "") for m in fw.memory.history
               if m.get("role") == "assistant"]
    text = " ".join(replies)
    assert "视觉模型的 Key" in text, text
    assert not fw._vision_worker, "没有 Key 不该起视觉线程"


def test_native_frame_polish_is_safe(fw_and_window):
    """去系统白边的 DWM 调用在离屏/老系统上都不能抛异常。"""
    from ui.workspace_window import _polish_native_frame
    _fw, w, _path = fw_and_window
    _polish_native_frame(w)      # 不崩即通过


def test_new_turn_drops_previous_read_evidence(fw_and_window):
    """上一轮读过简历，这一轮问图片时不能还挂着简历的证据卡。"""
    fw, _w, _path = fw_and_window
    fw._turn_evidence = {"name": "王智德_简历.pdf"}
    fw._begin_turn("你看完图片了吗")
    assert fw._turn_evidence is None


def test_followup_reply_is_merged_into_one_message(fw_and_window):
    """读文件/搜索的跟进回答要和前半句合成一条，不能显示成两条断开的消息。"""
    fw, _w, _path = fw_and_window
    fw.memory.history = []
    fw._begin_turn("读一下简历")
    fw._reply_parts = ["遵命，我这就读这份简历。"]
    fw._turn_steps = [("执行动作", "读取资料 · 《简历.pdf》")]
    fw._followup_scheduled = True      # 跟进轮还没跑：先别落历史
    fw._action_queue = []
    fw._run_next_action()
    assert not [m for m in fw.memory.history if m["role"] == "assistant"]

    fw._followup_scheduled = False
    fw._reply_parts.append("这份简历含金量不错，项目经历扎实。")
    fw._run_next_action()
    replies = [m for m in fw.memory.history if m["role"] == "assistant"]
    assert len(replies) == 1
    assert "含金量" in replies[0]["content"]
    assert "遵命" in replies[0]["content"]


def test_plan_requested_renders_inline_card(fw_and_window):
    """工作台模式下计划确认卡要就地渲染，不 popup 桌宠浮窗。"""
    _fw, w, _path = fw_and_window
    w.switch_page(0)
    w._on_plan_requested(["打开文件", "读取内容", "生成摘要"])
    assert w._pending_plan_steps == ["打开文件", "读取内容", "生成摘要"]
    w._refresh_chat()
    widgets = [w._chat_layout.itemAt(i).widget()
               for i in range(w._chat_layout.count())]
    assert any(isinstance(item, _PlanAskCard) for item in widgets)
    w._pending_plan_steps = None


def test_plan_card_does_not_pop_up_over_the_workspace(fw_and_window):
    """工作台开着时，计划确认改走对话流，不从「看不见的桌宠」冒出一张卡。

    工作台模式会隐藏桌宠本体，旧实现只看移动控制器上的标记（永远 False），
    于是一张孤零零的计划卡浮在工作台上——用户眼里就是凭空冒出来的。
    """
    fw, w, _path = fw_and_window
    inline, popups = [], []
    fw.plan_requested.connect(lambda steps: inline.append(list(steps)))

    class _FakeCard:
        def popup(self, steps, _x=0, _y=0):
            popups.append(list(steps))

    class _FakePetWindow:
        _workspace_mode = True
        workspace = w

    fw.plan_card = _FakeCard()
    fw.pet_window = _FakePetWindow()
    try:
        fw._do_show_plan({"steps": ["打开文件", "读内容"]})
    finally:
        fw.pet_window = None
        fw.plan_card = None
        fw._plan = None
        fw._plan_done = 0
        fw._plan_pending_queue = []
        w._pending_plan_steps = None
    assert popups == [], "工作台模式下不许再 popup 桌宠计划浮窗"
    assert inline == [["打开文件", "读内容"]]


def _file_mime(*paths) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return mime


def test_ctrl_v_pastes_files_as_attachments(fw_and_window, tmp_path):
    """在资源管理器复制的文件，在命令栏 Ctrl+V 要变成附件而不是一串路径文字。"""
    _fw, w, _path = fw_and_window
    sample = tmp_path / "季度报告.txt"
    sample.write_text("hello", encoding="utf-8")
    QApplication.clipboard().setMimeData(_file_mime(sample))
    try:
        event = QKeyEvent(QEvent.KeyPress, Qt.Key_V, Qt.ControlModifier)
        assert w.eventFilter(w._chat_input, event) is True
        # Qt 的 toLocalFile() 给的是正斜杠，比较时统一成系统分隔符
        assert os.path.normpath(str(sample)) in [
            os.path.normpath(p) for p in w._attached_files]
        assert w._chat_input.text() == ""      # 没把路径当文字塞进输入框
    finally:
        QApplication.clipboard().clear()


def test_ctrl_v_keeps_plain_text_paste_working(fw_and_window):
    """剪贴板里是文字时不能拦：拦了会变成「连字都粘不进去」。"""
    _fw, w, _path = fw_and_window
    mime = QMimeData()
    mime.setText("普通文字")
    QApplication.clipboard().setMimeData(mime)
    try:
        event = QKeyEvent(QEvent.KeyPress, Qt.Key_V, Qt.ControlModifier)
        assert w.eventFilter(w._chat_input, event) is False
        assert w._attached_files == []
    finally:
        QApplication.clipboard().clear()


def test_ctrl_v_pastes_clipboard_image_as_attachment(fw_and_window):
    """截图 / 网页里复制的图（剪贴板里只有位图、没有文件）也要能粘成附件。"""
    from PyQt5.QtGui import QImage

    _fw, w, _path = fw_and_window
    img = QImage(8, 8, QImage.Format_RGB32)
    img.fill(Qt.red)
    mime = QMimeData()
    mime.setImageData(img)
    QApplication.clipboard().setMimeData(mime)
    try:
        event = QKeyEvent(QEvent.KeyPress, Qt.Key_V, Qt.ControlModifier)
        assert w.eventFilter(w._chat_input, event) is True
        assert len(w._attached_files) == 1
        pasted = Path(w._attached_files[0])
        assert pasted.suffix.lower() == ".png"
        assert pasted.exists()          # 落盘了才谈得上发送给视觉模型
        assert w._chat_input.text() == ""
    finally:
        QApplication.clipboard().clear()


def test_send_pasted_image_asks_vision_in_one_turn(fw_and_window, tmp_path,
                                                   monkeypatch):
    """只粘一张图、不写字就回车：默认问「这张图里有什么」，路径一起发出去。"""
    from PyQt5.QtGui import QImage

    fw, w, _path = fw_and_window
    image = tmp_path / "pasted.png"
    img = QImage(4, 4, QImage.Format_RGB32)
    img.fill(Qt.red)
    assert img.save(str(image), "PNG")
    w._attach_paths([image])
    seen = []
    monkeypatch.setattr(fw, "send_command", lambda text: seen.append(text))
    w._send()
    assert len(seen) == 1
    assert "看看这张图" in seen[0]
    assert str(image) in seen[0]
    assert w._attached_files == [], "发出去之后附件要清空"


def test_drop_files_onto_composer_adds_attachments(fw_and_window, tmp_path):
    """从资源管理器拖文件到命令栏：松手就加入附件。"""
    from PyQt5.QtCore import QPointF

    _fw, w, _path = fw_and_window
    one = tmp_path / "a.md"
    one.write_text("# a", encoding="utf-8")
    two = tmp_path / "b.md"
    two.write_text("# b", encoding="utf-8")
    mime = _file_mime(one, two)
    # mime 必须留一个 Python 引用：QDropEvent 只存 C++ 指针，不留引用会在
    # eventFilter 读 mimeData() 时读到已回收对象（实测直接 access violation）
    event = QDropEvent(QPointF(20, 20), Qt.CopyAction, mime,
                       Qt.LeftButton, Qt.NoModifier)
    assert w.eventFilter(w._composer, event) is True
    attached = [os.path.normpath(p) for p in w._attached_files]
    assert os.path.normpath(str(one)) in attached
    assert os.path.normpath(str(two)) in attached
    # 拖放提示要收回来，否则命令栏会一直挂着强调色虚线
    assert w._composer.property("dropping") == "false"



def test_send_button_becomes_stop_while_waiting(fw_and_window, monkeypatch):
    """加载中发送键要变「停止」：再点只中断，不会又发一条出去。"""
    fw, w, path = fw_and_window
    sent, cancelled = [], []
    monkeypatch.setattr(fw, "send_command", lambda t: sent.append(t))
    monkeypatch.setattr(fw, "cancel_current", lambda: cancelled.append(1))
    w._awaiting_reply = True
    w._sync_send_button()
    assert w._send_waiting is True
    w._send()
    assert cancelled == [1] and sent == []
    w._awaiting_reply = False
    w._sync_send_button()
    assert w._send_waiting is False
