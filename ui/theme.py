# -*- coding: utf-8 -*-
"""凌零唯一的设计令牌源：颜色 / 间距 / 圆角 / 层级 + 一份全局样式表。

设计语言：石墨仪表面板（Graphite Instrument Panel）
--------------------------------------------------
参考 2025-2026 年桌面工具类的成熟做法（Linear 的近黑画布 + 单一靛蓝交互色、
Raycast 的四级表面阶梯 + 1px 发丝边界、Vercel Geist 的紧凑字号阶梯）：

  * **表面只分四档**，从画布到抬升逐级 +1 明度，不再随手加灰：
    ``BG``（画布）→ ``SURFACE``（卡片）→ ``SURFACE2``（卡片内嵌）→
    ``ELEVATED``（悬停 / 菜单 / 键帽）。
  * **边界靠 1px 发丝，不靠阴影**：结构靠 ``BORDER`` 描边，只有浮层才允许阴影。
  * **强调色只留一个**：靛蓝 ``ACCENT`` 只给主操作、焦点环、选中态；
    其余全部无彩。成功 / 警告 / 失败三色只做状态点，不做装饰。
  * **圆角有梯度**：控件 6 / 输入与按钮 8 / 卡片 10 / 容器与气泡 12，
    药丸形留给 chip。圆角不再到处 14，避免「圆滚滚的玩具感」。
  * **字号阶梯收敛在 11~17**：层级靠字重与颜色区分，不靠一味放大。

用法：
    from ui import theme
    theme.install(app)                 # main.py 建好 QApplication 后
    theme.set_theme("light")           # 任意处切主题，全体窗口同步换肤
    theme.T("ACCENT")                  # 取当前主题的某个色值
    theme.build_qss(theme.DARK)        # 需要离线拼样式时

深色是默认基调，浅色保留但同样由令牌驱动。桌宠浮层用 ``FLOAT_*`` 半透明深底
+ 浅字：贴在任意壁纸上都有足够对比度，浅色主题下也不会变成刺眼的白卡片。
"""

from __future__ import annotations

from .typography import (FONT_STACK, MONO_STACK, SZ, WT, apply_qss_tokens,
                          qss_tokens)

# ------------------------------------------------------------
# 主题令牌
# ------------------------------------------------------------
DARK = dict(
    # 表面层级：画布 -> 内容面板 -> 卡片 -> 内嵌 -> 抬升，五档逐级 +5~6 明度。
    # 底色不是纯黑而是 Anthropic 的「暖黑」#141413：带一点暖棕，
    # 比冷黑更耐看、更像成品，而不是"没设计过的深色主题"。
    BG="#12110F", PANEL="rgba(30, 29, 26, 228)", PANEL_BORDER="#35332D",
    SURFACE="rgba(41, 39, 34, 236)", SURFACE2="#2C2A25", ELEVATED="#36342E",
    BORDER="#35332D", BORDER_STRONG="#4B4840",
    # 文字三档：暖白 / 暖灰 / 说明
    TEXT="#F5F2E9", TEXT2="#B5B0A2", TEXT3="#7E7A6E",
    # 强调色：陶土橙，只给链接 / 选中 / 焦点
    ACCENT="#C96442", ACCENT_HOVER="#D97757", ACCENT_TEXT="#FAF8F1",
    ACCENT_SOFT="#33241E", ACCENT_LINE="#5E3C2F",
    # 主按钮用「墨色实心」：深色主题下是米白纸片，浅色主题下是深墨绿，
    # 都比彩色按钮更克制、更像印刷品上的一个色块
    INK="#E9E4D6", INK_TEXT="#1B1A16",
    GOOD="#788C5D", WARN="#D9A05B", BAD="#C2553F", INFO="#6A9BCC",
    HOVER="#26241F", PRESS="#2C2A24", SELECTED="#33241E",
    # 左侧导航：半透明暖黑，让底下的纸质纹理透出来
    NAV="rgba(17, 16, 14, 220)", NAV_TEXT="#B5B0A2", NAV_ACTIVE="rgba(46, 44, 38, 235)",
    NAV_VEIL="rgba(20, 19, 17, 196)",
    # 聊天气泡：我方=陶土暗底，对方=纸片
    BUBBLE_ME="#33241E", BUBBLE_ME_TEXT="#F4E2DA", BUBBLE_ME_BORDER="#553529",
    BUBBLE_AI="rgba(41, 39, 34, 240)", BUBBLE_AI_TEXT="#F5F2E9",
    BUBBLE_AI_BORDER="#35332D",
    CODE_BG="#1B1A17",
    # 浮层（桌宠侧气泡/输入条/历史面板/计划卡）
    FLOAT_BG="rgba(26, 25, 22, 244)", FLOAT_BG2="rgba(33, 31, 27, 246)",
    FLOAT_BORDER="rgba(250, 244, 232, 26)", FLOAT_TEXT="#FAF8F1",
    FLOAT_MUTED="#B5B0A2",
    SCROLL="#3D3A33", SCROLL_HOVER="#4F4B42", SCROLL_BG="transparent",
    SHADOW="rgba(0, 0, 0, 160)",
    TABLE_ALT="rgba(255, 250, 240, 8)", TABLE_HEAD="rgba(255, 250, 240, 5)",
)

LIGHT = dict(
    # 浅色是象牙纸（未漂白的纸），底纹上会再叠极淡的油画水洗
    BG="#EDE9DE", PANEL="rgba(251, 249, 242, 226)", PANEL_BORDER="#D8D2C2",
    SURFACE="rgba(253, 251, 245, 246)", SURFACE2="#F1EDE1", ELEVATED="#E6E1D2",
    BORDER="#DFD9C8", BORDER_STRONG="#C7C0AE",
    TEXT="#1B1A16", TEXT2="#5E5A50", TEXT3="#8E897C",
    ACCENT="#B4593A", ACCENT_HOVER="#C96442", ACCENT_TEXT="#FBF8F1",
    ACCENT_SOFT="#F4E4DB", ACCENT_LINE="#DFBEAC",
    INK="#24362E", INK_TEXT="#F7F4EA",
    GOOD="#5F7544", WARN="#8A6314", BAD="#A33B27", INFO="#4A7BA6",
    HOVER="#EDE8DA", PRESS="#E4DED0", SELECTED="#F4E4DB",
    NAV="rgba(244, 241, 231, 215)", NAV_TEXT="#57534A", NAV_ACTIVE="#E9E3D4",
    NAV_VEIL="rgba(246, 243, 234, 168)",
    BUBBLE_ME="#F2DFD3", BUBBLE_ME_TEXT="#4A2A1F", BUBBLE_ME_BORDER="#DFC0AE",
    BUBBLE_AI="rgba(252, 250, 244, 240)", BUBBLE_AI_TEXT="#1B1A16",
    BUBBLE_AI_BORDER="#E1DBCB",
    CODE_BG="#F2EEE3",
    # 浅色主题下浮层仍是半透明暖深底：桌宠贴在桌面上，深底才压得住壁纸
    FLOAT_BG="rgba(26, 25, 22, 242)", FLOAT_BG2="rgba(33, 31, 27, 244)",
    FLOAT_BORDER="rgba(250, 244, 232, 26)", FLOAT_TEXT="#FAF8F1",
    FLOAT_MUTED="#B5B0A2",
    SCROLL="#C7C0AE", SCROLL_HOVER="#B0A896", SCROLL_BG="transparent",
    SHADOW="rgba(58, 48, 32, 36)",
    TABLE_ALT="rgba(180, 160, 120, 10)", TABLE_HEAD="rgba(180, 160, 120, 16)",
)

PALETTES = {"dark": DARK, "light": LIGHT}

# 间距阶梯：4 的倍数，控件之间的距离只允许取这几档
SP = dict(xs=4, s=8, m=12, l=16, xl=24, xxl=32)
# 圆角阶梯：标签 3 / 控件 4 / 卡片 6 / 容器 8 / 药丸
# 参考那种纸品排印感是「近直角」——暖色加大圆角最容易显廉价，
# 所以圆角压到 3~8，只有胶囊标签保留全圆角。
RD = dict(s=3, m=4, l=6, xl=8, pill=999)
# 常用尺寸
DIM = dict(
    nav_w=236,            # 左侧导航宽
    topbar_h=56,          # 顶栏高
    composer_h=44,        # 输入框高
    btn_h=32,             # 常规按钮高
    nav_item_h=34,        # 导航项高
    table_row_h=34,       # 表格行高
    bubble_max_ratio=0.68,  # 气泡最多占可视宽的 68%
    bubble_min_w=280,
    bubble_text_x=28,       # 文本区比气泡窄这么多：QSS padding 13+13 + border 1+1（实测）
    bubble_pad_x=38,        # 算宽度时占位 = 上面 28 + QLabel 自身 8 + 余量 2（实测 sizeHint）
    bubble_pad_y=20,        # 算高度时占位 = padding 9+9 + border 1+1（实测单行 14px 高 40）
    float_bubble_text_w=430,  # 桌宠头顶气泡文本区最大宽，超了自动换行
    card_path_w=360,        # 信息卡片里路径一行的限宽
    plan_card_w=560,        # 任务计划卡宽：与历史面板同一量级，不再横贯半屏
    grant_card_w=430,       # 授权卡宽：三个按钮竖排 + 后果说明，窄了文字会换行
)

# ------------------------------------------------------------
# 全局样式表模板（占位符替换，避免 f-string 把 QSS 花括号当语法）
# ------------------------------------------------------------
TEMPLATE = """
/* ============================================================
   0. 基础
   ============================================================ */
QWidget { font-family: __FONT_STACK__; color: __TEXT__; }
/* 顶层窗口底色。预览台是裸 QWidget 窗口，不在 QMainWindow/QDialog 里，
   不点名就会退回系统浅灰，深色控件贴在浅色底上标签直接看不见。 */
QMainWindow, QDialog, QWidget#previewWindow { background: __BG__; }
/* 工作台底层不是纯色，而是 ui/backdrop.py 自绘的纸感底纹（见该文件注释），
   所以 central 必须透明，把绘制权让出去 */
QWidget#central { background: transparent; }
QToolTip {
    background: __ELEVATED__; color: __TEXT__; border: 1px solid __BORDER_STRONG__;
    padding: 6px 9px; border-radius: __RD_S__px; font-size: __FS_CAPTION__px;
}

/* ============================================================
   1. 菜单：贴边浮层，发丝边界，无阴影堆叠
   ============================================================ */
QMenuBar { background: transparent; color: __TEXT3__;
           border: none; font-size: __FS_CAPTION__px; }
QMenuBar::item { padding: 5px 9px; border-radius: __RD_S__px; background: transparent; }
QMenuBar::item:selected { background: __SURFACE2__; color: __TEXT__; }
QMenu { background: __SURFACE__; color: __TEXT__; border: 1px solid __BORDER_STRONG__;
        border-radius: __RD_L__px; padding: 5px; font-size: __FS_SMALL__px; }
QMenu::item { padding: 7px 26px 7px 12px; border-radius: __RD_S__px; }
QMenu::item:selected { background: __SURFACE2__; color: __TEXT__; }
QMenu::item:disabled { color: __TEXT3__; }
QMenu::separator { height: 1px; background: __BORDER__; margin: 5px 8px; }

/* ============================================================
   2. 滚动条：细、随主题、无箭头
   ============================================================ */
QScrollBar:vertical { background: __SCROLL_BG__; width: 10px; margin: 3px 2px 3px 0; }
QScrollBar:horizontal { background: __SCROLL_BG__; height: 10px; margin: 0 3px 2px 3px; }
QScrollBar::handle { background: __SCROLL__; border-radius: 4px; min-height: 28px; min-width: 28px; }
QScrollBar::handle:hover { background: __SCROLL_HOVER__; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QAbstractScrollArea::corner { background: transparent; border: none; }

/* ============================================================
   3. 文本
   ============================================================ */
QLabel { background: transparent; color: __TEXT__; font-size: __FS_BODY__px; }
QLabel[role="muted"] { color: __TEXT2__; font-size: __FS_CAPTION__px; }
QLabel[role="mono"] { font-family: __MONO_STACK__; font-size: __FS_SMALL__px; }

/* ============================================================
   4. 输入：内嵌表面 + 焦点环
   ============================================================ */
QLineEdit, QTextEdit, QPlainTextEdit {
    background: __SURFACE2__; color: __TEXT__; border: 1px solid __BORDER__;
    border-radius: __RD_M__px; padding: 7px 10px; font-size: __FS_BODY__px;
    selection-background-color: __ACCENT__; selection-color: __ACCENT_TEXT__;
}
QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover { border-color: __BORDER_STRONG__; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
    border: 1px solid __ACCENT__; background: __SURFACE__;
}
QLineEdit:disabled, QTextEdit:disabled { color: __TEXT3__; background: __SURFACE__; }

/* ============================================================
   5. 按钮：默认「无底 + 发丝边」，只有主操作才上色
   ============================================================ */
QPushButton {
    background: transparent; color: __TEXT__; border: 1px solid __BORDER__;
    border-radius: __RD_M__px; padding: 6px 13px; font-size: __FS_SMALL__px;
}
QPushButton:hover { background: __SURFACE2__; border-color: __BORDER_STRONG__; }
QPushButton:pressed { background: __PRESS__; }
QPushButton:disabled { color: __TEXT3__; border-color: __BORDER__; background: transparent; }
QPushButton:checked { background: __ACCENT_SOFT__; border-color: __ACCENT_LINE__; color: __TEXT__; }
/* 主按钮 = 墨色实心（浅色下深墨绿、深色下米白纸片），悬停转陶土；
   比彩色按钮更像印在纸上的一个实心色块，也更克制 */
QPushButton[role="primary"] {
    background: __INK__; color: __INK_TEXT__; border: 1px solid __INK__;
    font-weight: __WT_MEDIUM__;
}
QPushButton[role="primary"]:hover {
    background: __ACCENT__; border-color: __ACCENT__; color: __ACCENT_TEXT__;
}
QPushButton[role="danger"] { background: transparent; color: __BAD__; border: 1px solid __BORDER__; }
QPushButton[role="danger"]:hover { background: rgba(255, 97, 97, 26); border-color: __BAD__; }
QToolButton {
    background: transparent; color: __TEXT2__; border: none;
    border-radius: __RD_S__px; padding: 4px;
}
QToolButton:hover { background: __SURFACE2__; color: __TEXT__; }

/* ============================================================
   6. 勾选 / 下拉
   ============================================================ */
QCheckBox, QRadioButton { color: __TEXT__; font-size: __FS_SMALL__px; spacing: 8px; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator { width: 15px; height: 15px; }
QCheckBox::indicator { border: 1px solid __BORDER_STRONG__; border-radius: 4px; background: __SURFACE2__; }
QCheckBox::indicator:hover { border-color: __ACCENT__; }
QCheckBox::indicator:checked { background: __ACCENT__; border-color: __ACCENT__; }
QRadioButton::indicator { border-radius: 8px; border: 1px solid __BORDER_STRONG__; background: __SURFACE2__; }
QRadioButton::indicator:checked { background: __ACCENT__; border-color: __ACCENT__; }
QComboBox {
    background: __SURFACE2__; color: __TEXT__; border: 1px solid __BORDER__;
    border-radius: __RD_M__px; padding: 6px 10px; font-size: __FS_SMALL__px;
}
QComboBox:hover { border-color: __BORDER_STRONG__; }
QComboBox:focus { border-color: __ACCENT__; }
QComboBox::drop-down { border: none; width: 20px; }

/* 聊天栏里的模型切换：一个轻量 chip，点开是模型菜单 */
QToolButton#modelSwitch {
    color: __TEXT2__; background: transparent;
    border: 1px solid transparent; border-radius: __RD_PILL__px;
    padding: 3px 10px; font-size: __FS_CAPTION__px;
}
QToolButton#modelSwitch:hover { background: __SURFACE__; color: __TEXT__;
                               border-color: __BORDER__; }
QToolButton#modelSwitch::menu-indicator { image: none; width: 0px; }
QComboBox QAbstractItemView {
    background: __SURFACE__; color: __TEXT__; border: 1px solid __BORDER_STRONG__;
    border-radius: __RD_M__px;
    selection-background-color: __SURFACE2__; selection-color: __TEXT__;
    outline: none; padding: 4px;
}

/* ============================================================
   7. 列表 / 表格：只留横向发丝，不要竖线网格
   ============================================================ */
QListWidget, QListView {
    background: __SURFACE__; color: __TEXT__; border: 1px solid __BORDER__;
    border-radius: __RD_L__px; padding: 4px; font-size: __FS_SMALL__px; outline: none;
}
QListWidget::item, QListView::item { border-radius: __RD_S__px; padding: 7px 9px; }
QListWidget::item:hover, QListView::item:hover { background: __HOVER__; }
QListWidget::item:selected, QListView::item:selected {
    background: __SURFACE2__; color: __TEXT__;
}
QTableWidget, QTableView {
    background: __SURFACE__; color: __TEXT__; border: 1px solid __BORDER__;
    border-radius: __RD_L__px; gridline-color: transparent;
    font-size: __FS_SMALL__px; alternate-background-color: __TABLE_ALT__;
    selection-background-color: __SELECTED__; selection-color: __TEXT__;
    outline: none;
}
QTableWidget::item, QTableView::item {
    padding: 0 10px; border: none; border-bottom: 1px solid __BORDER__;
}
QTableWidget::item:hover, QTableView::item:hover { background: __HOVER__; }
QTableWidget::item:selected, QTableView::item:selected {
    background: __SELECTED__; color: __TEXT__;
}
QHeaderView { background: transparent; }
QHeaderView::section {
    background: __TABLE_HEAD__; color: __TEXT3__; border: none;
    border-bottom: 1px solid __BORDER__; padding: 7px 10px;
    font-size: __FS_CAPTION__px; font-weight: __WT_MEDIUM__;
}
QTableView QTableCornerButton::section { background: __TABLE_HEAD__; border: none; }
/* 交付列表：做成「一行一条」的发丝表格，而不是浮在大空板子里的几行字 */
QListWidget#deliveryList { background: __SURFACE__; border: 1px solid __BORDER__;
                           border-radius: __RD_L__px; padding: 0; outline: none; }
QListWidget#deliveryList::item {
    background: transparent; color: __TEXT__; border-radius: 0;
    border-bottom: 1px solid __BORDER__; padding: 8px 12px;
    font-size: __FS_SMALL__px;
}
QListWidget#deliveryList::item:hover { background: __HOVER__; }
QListWidget#deliveryList::item:selected { background: __SELECTED__; color: __TEXT__; }

/* ============================================================
   8. 分组 / 选项卡 / 分割 / 进度
   ============================================================ */
QGroupBox {
    border: 1px solid __BORDER__; border-radius: __RD_L__px;
    margin-top: 12px; padding: 14px 12px 12px; font-size: __FS_SMALL__px;
    color: __TEXT__; background: transparent;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: __TEXT2__; }
QTabWidget::pane { border: 1px solid __BORDER__; border-radius: __RD_M__px; top: -1px; }
QTabBar::tab {
    background: transparent; color: __TEXT2__; border: none;
    padding: 7px 12px; border-radius: __RD_S__px; font-size: __FS_SMALL__px;
}
QTabBar::tab:selected { background: __SURFACE2__; color: __TEXT__; }
QSplitter::handle { background: __BORDER__; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
QProgressBar {
    background: __SURFACE2__; border: none; border-radius: 3px;
    height: 6px; text-align: center; color: __TEXT3__; font-size: __FS_MICRO__px;
}
QProgressBar::chunk { background: __ACCENT__; border-radius: 3px; }
QScrollBar#qt_scrollarea_hcontainer, QScrollBar#qt_scrollarea_vcontainer { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: __SURFACE2__; border-radius: 2px; }
QSlider::sub-page:horizontal { background: __ACCENT__; border-radius: 2px; }
QSlider::add-page:horizontal { background: __SURFACE2__; border-radius: 2px; }
QSlider::handle:horizontal {
    width: 12px; margin: -5px 0; border-radius: 6px;
    background: __TEXT__; border: 1px solid __BORDER_STRONG__;
}
QSlider::handle:horizontal:hover { background: __ACCENT__; border-color: __ACCENT__; }
QLabel#statusChip {
    color: __TEXT2__; background: __SURFACE2__; border: 1px solid __BORDER__;
    border-radius: __RD_PILL__px; padding: 5px 11px; font-size: __FS_CAPTION__px;
}

/* ============================================================
   9. 状态栏：只留一句操作反馈
   ============================================================ */
QStatusBar { background: transparent; color: __TEXT2__;
             border-top: 1px solid __BORDER__; font-size: __FS_CAPTION__px; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: __TEXT2__; font-size: __FS_CAPTION__px; background: transparent; }

/* ============================================================
   10. 滚动区视口保持透明，避免整块死黑
   ============================================================ */
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }

/* ============================================================
   11. 工作台外壳：导航 / 顶栏 / 内容画布
   ============================================================ */
/* 导航整条露出纸纹（只盖一层半透明米白保证字看得清）：
   左侧这一长条就是「画」，右侧面板才是「纸」，和参考图同一套结构 */
QWidget#navPanel { background: __NAV__; border: none;
                   border-right: 1px solid __BORDER__; }
/* 品牌区：一枚细描边角标 + 22px 大字 + 一行小字。
   参考那种纸品卡片的排印顺序（先角标、再大字），落差本身就是高级感 */
QWidget#brandBlock { background: transparent; }
QLabel#brandKicker {
    color: __TEXT2__; background: transparent;
    border: 1px solid __BORDER_STRONG__; border-radius: __RD_PILL__px;
    padding: 3px 10px; font-size: __FS_MICRO__px;
}
QLabel#brand { color: __TEXT__; font-size: __FS_DISPLAY__px;
               font-weight: __WT_MEDIUM__; }
QLabel#brandSub { color: __TEXT3__; font-size: __FS_MICRO__px; }
/* 导航项：左缘 2px 强调条标记当前页，比整块高亮更安静 */
QPushButton#navButton {
    color: __NAV_TEXT__; background: transparent; border: none;
    border-left: 2px solid transparent;
    border-radius: __RD_M__px; padding: 8px 10px; text-align: left;
    font-size: __FS_SMALL__px; font-weight: __WT_REGULAR__;
}
QPushButton#navButton:hover { background: __NAV_ACTIVE__; color: __TEXT__; }
QPushButton#navButton:checked {
    background: __NAV_ACTIVE__; color: __TEXT__;
    border-left: 2px solid __ACCENT__; font-weight: __WT_MEDIUM__;
}
QLabel#navGroupTitle { color: __TEXT3__; font-size: __FS_MICRO__px;
                       padding: 12px 10px 4px; font-weight: __WT_MEDIUM__; }
QLabel#navSection { color: __TEXT3__; font-size: __FS_MICRO__px;
                    padding: 14px 10px 5px; font-weight: __WT_MEDIUM__; }
QWidget#topBar { background: transparent; border: none; }
/* 对话页顶部的「对话 / 网页调试台」分段切换：两个药丸，选中只提亮表面 */
QWidget#viewTabs { background: transparent; }
QStackedWidget#chatViewStack { background: transparent; }
QPushButton#viewTab {
    background: transparent; color: __TEXT3__; border: 1px solid transparent;
    border-radius: __RD_PILL__px; padding: 5px 14px; font-size: __FS_SMALL__px;
}
QPushButton#viewTab:hover { color: __TEXT__; background: __HOVER__; }
QPushButton#viewTab:checked {
    background: __SURFACE2__; color: __TEXT__; border-color: __BORDER__;
    font-weight: __WT_MEDIUM__;
}
/* 内容面板：整块内容浮在画布上（Raycast / Linear 的 shell 结构）。
   面板比画布亮一档 + 1px 边 + 12px 圆角，是这套界面「有质感」的关键一层 */
QWidget#contentShell { background: __PANEL__; border: 1px solid __PANEL_BORDER__;
                       border-bottom: 1px solid rgba(0, 0, 0, 26);
                       border-radius: __RD_XL__px; }
/* 页面主标题用 22px：杂志式的「大标题 + 小说明」对比，是这套排印的骨架 */
QLabel#pageTitle { color: __TEXT__; font-size: __FS_DISPLAY__px; font-weight: __WT_MEDIUM__; }
QLabel#pageSubtitle { color: __TEXT3__; font-size: __FS_CAPTION__px; }
QFrame#vline { background: __BORDER__; border: none; max-width: 1px; }
/* 内容画布：不再包一层带边框的大卡片，让表格/卡片自己成为面板 */
QWidget#pageCard { background: transparent; border: none; border-radius: 0; }
QWidget#commandBar { background: __BG__; }
QWidget#composer {
    background: __SURFACE__; border: 1px solid __BORDER__;
    border-radius: __RD_XL__px;
}
QWidget#composer[focused="true"] { border: 1px solid __ACCENT_LINE__; }
/* 从资源管理器拖文件到命令栏：整条换成强调色虚线，明确「松手即加入附件」 */
QWidget#composer[dropping="true"] {
    border: 1px dashed __ACCENT__; background: __ACCENT_SOFT__;
}
QLineEdit#commandInput {
    background: transparent; border: none; padding: 0 4px;
    font-size: __FS_BODY__px;
}
QLineEdit#commandInput:focus { background: transparent; border: none; }
QPushButton#sendRound { background: __ACCENT__; color: __ACCENT_TEXT__; border: none;
                        border-radius: 16px; }
QPushButton#sendRound:hover { background: __ACCENT_HOVER__; }
QPushButton#sendRound:disabled { background: __SURFACE2__; }
/* 命令栏里的「选文件 / 选文件夹」：无底色，只在悬停时浮出，避免和发送键抢注意力 */
QPushButton#pickFile, QPushButton#pickDir { background: transparent; border: none;
                                            border-radius: __RD_M__px; }
QPushButton#pickFile:hover, QPushButton#pickDir:hover { background: __SURFACE2__; }
QPushButton#pickFile:pressed, QPushButton#pickDir:pressed { background: __PRESS__; }
/* 命令栏的「添加附件」：一个按钮带菜单（选文件 / 选文件夹），无底色只在悬停浮出 */
QToolButton#attachButton { background: transparent; border: none;
                           border-radius: __RD_M__px; }
QToolButton#attachButton:hover { background: __SURFACE2__; }
QToolButton#attachButton:pressed { background: __PRESS__; }
QToolButton#attachButton::menu-indicator { image: none; width: 0px; }
/* 命令栏里的「内置网页」开关：同款无底色按钮，展开时用强调色标出已打开 */
QToolButton#iconButton { background: transparent; border: 1px solid transparent;
                         border-radius: __RD_M__px; }
QToolButton#iconButton:hover { background: __SURFACE2__; }
QToolButton#iconButton:checked { background: __ACCENT_SOFT__;
                                 border: 1px solid __ACCENT_LINE__; }

/* 对话页右侧的内置网页：贴在同一页里的一块面板，用 1px 边分区，不加投影 */
QWidget#webPanel { background: __SURFACE__; border-left: 1px solid __BORDER__; }
QWidget#webPanelHead { background: __SURFACE2__; border-bottom: 1px solid __BORDER__; }
QLabel#webPanelTitle { color: __TEXT2__; font-size: __FS_CAPTION__px;
                       font-weight: __WT_MEDIUM__; letter-spacing: 0.6px; }

/* 对话页能力条：多智能体 / 知识库（未开启是描边，开启后填强调色） */
QWidget#capBar { background: transparent; }
QPushButton#capChip { background: transparent; color: __TEXT2__;
                      border: 1px solid __BORDER__; border-radius: __RD_PILL__px;
                      padding: 5px 13px; font-size: __FS_CAPTION__px; }
QPushButton#capChip:hover { color: __TEXT__; border-color: __BORDER_STRONG__; }
QPushButton#capChip:checked { color: __ACCENT_TEXT__; background: __ACCENT__;
                              border-color: __ACCENT__; }
QToolButton#kbManage { color: __TEXT2__; background: transparent;
                       border: 1px solid transparent; border-radius: __RD_S__px;
                       padding: 4px 9px; font-size: __FS_CAPTION__px; }
QToolButton#kbManage:hover { background: __SURFACE2__; color: __TEXT__; }
QToolButton#kbManage::menu-indicator { image: none; width: 0px; }
QLabel#capNote { color: __TEXT3__; font-size: __FS_CAPTION__px; }

/* 语音输入：录音中整颗按钮变红，给"正在采集"一个一眼可见的状态 */
QPushButton#voiceMic { background: transparent; border: none;
                       border-radius: __RD_M__px; }
QPushButton#voiceMic:hover { background: __SURFACE2__; }
QPushButton#voiceMic:pressed { background: __PRESS__; }
QPushButton#voiceMic[recording="true"] { background: __BAD__; }

/* 附件卡片：命令栏里挂出的文件/文件夹，浅底 + 圆角，删除键悬停变红 */
QWidget#attachmentCard { background: __SURFACE2__; border: 1px solid __BORDER__;
                         border-radius: __RD_M__px; }
QWidget#attachmentCard QLabel { border: none; color: __TEXT__; font-size: __FS_SMALL__px;
                                background: transparent; }
QWidget#attachmentCard QPushButton { border: none; color: __TEXT3__; font-weight: bold;
                                     font-size: __FS_SMALL__px; background: transparent; }
QWidget#attachmentCard QPushButton:hover { color: __BAD__; }

/* 卡片式分区 */
QWidget#card { background: __SURFACE__; border: 1px solid __BORDER__;
               border-radius: __RD_L__px; }
QLabel#cardTitle { color: __TEXT__; font-size: __FS_BODY__px; font-weight: __WT_SEMIBOLD__; }
QLabel#cardDesc { color: __TEXT2__; font-size: __FS_SMALL__px; }
QFrame#hline { background: __BORDER__; max-height: 1px; border: none; }

/* 确认弹框：和卡片同一套语言，替代系统 QMessageBox 的白底蓝问号 + Yes/No */
QDialog#confirmDialog { background: __BG__; }
QLabel#confirmMark {
    background: __ACCENT_SOFT__; color: __ACCENT__;
    border: 1px solid __ACCENT_LINE__; border-radius: 14px;
    font-size: __FS_BODY__px; font-weight: __WT_SEMIBOLD__;
}
QLabel#confirmTitle { color: __TEXT__; font-size: __FS_LEAD__px;
                      font-weight: __WT_SEMIBOLD__; }
QWidget#confirmItem { background: __SURFACE__; border: 1px solid __BORDER__;
                      border-radius: __RD_M__px; }
QLabel#confirmItemTitle { color: __TEXT__; font-size: __FS_SMALL__px;
                          font-weight: __WT_MEDIUM__; }
QLabel#confirmItemNote { color: __TEXT3__; font-size: __FS_CAPTION__px; }

/* 空状态：图标 + 一句标题 + 一句说明，居中且克制 */
QWidget#emptyState { background: transparent; }
/* 空状态的图标改成一枚「细描边小方标」，像参考图里 SKILL 01 / 04 那种标签 */
QLabel#emptyStateMark {
    background: transparent; border: 1px solid __BORDER_STRONG__;
    border-radius: __RD_M__px; padding: 9px;
}
QLabel#emptyStateTitle { color: __TEXT__; font-size: __FS_DISPLAY__px;
                         font-weight: __WT_MEDIUM__; }
QLabel#emptyStateDesc { color: __TEXT3__; font-size: __FS_SMALL__px; }
QLabel#emptyState { color: __TEXT3__; font-size: __FS_BODY__px; }
/* 对话空态里的建议：一排可点的胶囊，点一下就把句子填进输入框 */
QPushButton#suggestChip {
    background: transparent; color: __TEXT2__; border: 1px solid __BORDER__;
    border-radius: __RD_PILL__px; padding: 6px 12px; font-size: __FS_CAPTION__px;
}
QPushButton#suggestChip:hover { background: __SURFACE2__; color: __TEXT__;
                                border-color: __BORDER_STRONG__; }

/* 工作台里其余仍在使用的控件名 */
/* 新建对话：导航里唯一的主操作，用描边+浅底而不是实心靛蓝，
   把唯一的实心强调色留给命令栏的发送键 */
QPushButton#newConv {
    background: __INK__; color: __INK_TEXT__; border: 1px solid __INK__;
    border-radius: __RD_M__px; padding: 8px 11px; text-align: left;
    font-size: __FS_SMALL__px; font-weight: __WT_MEDIUM__;
}
QPushButton#newConv:hover { background: __ACCENT__; border-color: __ACCENT__;
                            color: __ACCENT_TEXT__; }
QStackedWidget#tableZone { background: transparent; }
QLabel#navGroupBody { color: __TEXT3__; font-size: __FS_CAPTION__px; padding: 0 10px; }
/* 本机访问的分组计数是可点的入口，要长得像按钮 */
QPushButton#navGroupLink {
    color: __TEXT2__; background: transparent; border: 1px solid __BORDER__;
    border-radius: __RD_M__px; padding: 5px 9px; text-align: left;
    font-size: __FS_CAPTION__px;
}
QPushButton#navGroupLink:hover { background: __SURFACE2__; color: __TEXT__; }
/* 本机访问页：空态、读取证据卡、格式说明 */
QLabel#grantEmpty { color: __TEXT3__; font-size: __FS_SMALL__px; padding: 4px 0; }
QLabel#grantFormats { color: __TEXT3__; font-size: __FS_CAPTION__px; padding: 6px 0; }
QLabel#grantEvidenceCard {
    color: __TEXT2__; background: __SURFACE2__; border: 1px solid __BORDER__;
    border-radius: __RD_M__px; padding: 8px 11px; font-size: __FS_CAPTION__px;
}
QWidget#navFoot { background: __NAV__; border-top: 1px solid __BORDER__; }
QPushButton#updateBtn {
    background: transparent; color: __TEXT3__; border: 1px solid __BORDER__;
    border-radius: __RD_PILL__px; padding: 3px 9px; font-size: __FS_MICRO__px;
}
QPushButton#updateBtn:hover { background: __SURFACE2__; color: __TEXT__; }
/* 顶栏操作按钮：一律带文字，避免「纯图标看不懂点的是什么」 */
QPushButton#topButton {
    background: transparent; color: __TEXT2__; border: 1px solid transparent;
    border-radius: __RD_M__px; padding: 5px 9px; font-size: __FS_CAPTION__px;
}
QPushButton#topButton:hover {
    background: __SURFACE2__; color: __TEXT__; border-color: __BORDER__;
}
QPushButton#topButton:pressed { background: __PRESS__; }
QPushButton#ghostButton {
    background: transparent; color: __TEXT__; border: 1px solid __BORDER__;
    border-radius: __RD_M__px; padding: 6px 12px; font-size: __FS_SMALL__px;
}
QPushButton#ghostButton:hover { background: __SURFACE2__; border-color: __BORDER_STRONG__; }
QTextBrowser#detailView {
    background: __SURFACE__; color: __TEXT__; border: 1px solid __BORDER__;
    border-radius: __RD_M__px; padding: 10px 12px; font-size: __FS_SMALL__px;
}
QScrollArea#chatScroll { background: transparent; border: none; }
QWidget#chatList { background: transparent; }
QLabel#feedbackLabel {
    color: __TEXT3__; background: transparent; padding: 2px 10px;
    border-radius: __RD_S__px; font-size: __FS_CAPTION__px;
}
QLabel#feedbackLabel[role="good"] { color: __GOOD__; }
QLabel#feedbackLabel[role="bad"] { color: __BAD__; }

/* ============================================================
   12. 聊天气泡：我方靛蓝低饱和底，对方内嵌表面；尾角切平做指向
   ============================================================ */
QLabel#bubbleMe {
    background: __BUBBLE_ME__; color: __BUBBLE_ME_TEXT__;
    border: 1px solid __BUBBLE_ME_BORDER__;
    border-radius: __RD_XL__px; border-bottom-right-radius: __RD_S__px;
    padding: 9px 13px; font-size: __FS_BODY__px;
}
QLabel#bubbleAi {
    background: __BUBBLE_AI__; color: __BUBBLE_AI_TEXT__;
    border: 1px solid __BUBBLE_AI_BORDER__;
    border-radius: __RD_XL__px; border-bottom-left-radius: __RD_S__px;
    padding: 9px 13px; font-size: __FS_BODY__px;
}
QLabel#bubbleMeta { color: __TEXT3__; font-size: __FS_MICRO__px; }
/* 思考中的占位气泡：与 AI 气泡同形，弱化成灰字 */
QLabel#bubbleThinking {
    background: __BUBBLE_AI__; color: __TEXT3__;
    border: 1px solid __BUBBLE_AI_BORDER__;
    border-radius: __RD_XL__px; border-bottom-left-radius: __RD_S__px;
    padding: 9px 13px; font-size: __FS_BODY__px;
}
/* 处理过程里的单步：进行中 ● / 已完成 ✓ */
QLabel#agentStep { color: __TEXT2__; font-size: __FS_SMALL__px; padding: 1px 0; }
/* 思考过程折叠卡片：头部整行可点，步骤是主副两级文字 + 状态点 + 次数徽章 */
QWidget#stepCard { background: __SURFACE__; border: 1px solid __BORDER__;
                   border-radius: __RD_M__px; }
QLabel#stepTitle { color: __TEXT__; font-size: __FS_BODY__px; font-weight: 600; }
QLabel#stepTitleLive { color: __TEXT__; font-size: __FS_BODY__px; font-weight: 600; }
QPushButton#stepHead {
    color: __TEXT2__; background: transparent; border: none;
    font-size: __FS_SMALL__px; font-weight: __WT_MEDIUM__;
    padding: 2px 2px; text-align: left;
}
QPushButton#stepHead:hover { color: __TEXT__; }
QLabel#stepStage { color: __TEXT__; font-size: __FS_SMALL__px;
                   font-weight: __WT_MEDIUM__; }
QLabel#stepStageLive { color: __ACCENT__; font-size: __FS_SMALL__px;
                       font-weight: __WT_MEDIUM__; }
QLabel#stepDetail { color: __TEXT3__; font-size: __FS_CAPTION__px;
                    padding-left: 14px; }
/* 工作台内的计划确认卡 */
QWidget#planCard { background: __SURFACE__; border: 1px solid __BORDER__;
                   border-radius: __RD_L__px; }
QLabel#planCardTitle { color: __TEXT__; font-size: __FS_BODY__px;
                       font-weight: __WT_SEMIBOLD__; }
QLabel#planCardStep { color: __TEXT2__; font-size: __FS_SMALL__px; }
QPushButton#planStart { background: __INK__; color: __INK_TEXT__; border: none;
                        border-radius: __RD_M__px; padding: 6px 14px;
                        font-weight: __WT_MEDIUM__; }
QPushButton#planStart:hover { background: __ACCENT__; color: __ACCENT_TEXT__; }
QPushButton#planCancel { background: transparent; color: __TEXT2__;
                         border: 1px solid __BORDER__;
                         border-radius: __RD_M__px; padding: 6px 14px; }
QPushButton#planCancel:hover { color: __TEXT__; background: __SURFACE2__; }
/* 对话页图片缩略图（视觉定位标注图等）：点开在工作台内看大图 */
QLabel#imageThumb {
    background: __SURFACE__; border: 1px solid __BORDER__;
    border-radius: __RD_M__px; padding: 4px;
}

/* 系统事件（文档已生成 / 提醒触发等）：弱化通栏提示，不占气泡、不抢对话注意力 */
QLabel#systemNote {
    color: __TEXT3__; font-size: __FS_CAPTION__px;
    background: transparent; border: 1px dashed __BORDER__;
    border-radius: __RD_S__px; padding: 4px 10px;
}

/* ============================================================
   13. 桌宠侧浮层（objectName 沿用 ui_manager / input_dialog / plan_card）
   统一为半透明深底 + 浅字，贴在任意壁纸上都读得清
   ============================================================ */
QWidget#inputPanel, QWidget#historyPanel, QWidget#bubblePanel,
QWidget#cardPanel, QWidget#planCard, QWidget#grantCard, QWidget#taskPanel {
    background: __FLOAT_BG__; border: 1px solid __FLOAT_BORDER__;
    border-radius: __RD_XL__px;
}
QLabel#bubbleLabel { background: transparent; color: __FLOAT_TEXT__;
                     font-size: __FS_BODY__px; }
QLabel#cardTitleFloat, QLabel#historyTitle, QLabel#planTitle {
    color: __FLOAT_TEXT__; font-size: __FS_LEAD__px; font-weight: __WT_SEMIBOLD__;
    background: transparent;
}
QLabel#cardPath, QLabel#cardSize { color: __FLOAT_MUTED__;
                                   font-family: __MONO_STACK__; font-size: __FS_CAPTION__px;
                                   background: transparent; }
QLineEdit#inputEdit {
    background: rgba(255, 255, 255, 18); color: __FLOAT_TEXT__;
    border: 1px solid __FLOAT_BORDER__; border-radius: __RD_M__px;
    padding: 0 10px; font-size: __FS_BODY__px;
    selection-background-color: __ACCENT__;
}
QLineEdit#inputEdit:focus { border: 1px solid __ACCENT__; background: rgba(255, 255, 255, 28); }
QPushButton#sendButton {
    background: __ACCENT__; color: __ACCENT_TEXT__; border: none;
    border-radius: __RD_M__px; padding: 0 14px; font-size: __FS_SMALL__px;
    font-weight: __WT_MEDIUM__;
}
QPushButton#sendButton:hover { background: __ACCENT_HOVER__; }
QPushButton#barButton, QPushButton#miniButton, QPushButton#historyClear {
    background: rgba(255, 255, 255, 16); color: __FLOAT_TEXT__;
    border: 1px solid __FLOAT_BORDER__; border-radius: __RD_M__px;
    padding: 0 11px; font-size: __FS_SMALL__px;
}
QPushButton#barButton:hover, QPushButton#miniButton:hover,
QPushButton#historyClear:hover { background: rgba(255, 255, 255, 30); }
QPushButton#exitButton { background: transparent; color: __BAD__;
                         border: 1px solid __BAD__; border-radius: __RD_M__px;
                         padding: 0 14px; font-size: __FS_SMALL__px; }
QPushButton#exitButton:hover { background: rgba(255, 97, 97, 40); }
QPushButton#historyClose, QPushButton#cardClose, QPushButton#settingsClose {
    background: transparent; border: none; color: __FLOAT_MUTED__;
    border-radius: __RD_S__px; padding: 2px 8px; font-size: __FS_LEAD__px;
}
QPushButton#historyClose:hover, QPushButton#cardClose:hover,
QPushButton#settingsClose:hover { background: rgba(255, 97, 97, 46); color: #FFD9D6; }
QLabel#historyTip, QLabel#historyTime, QLabel#historyCount {
    color: __FLOAT_MUTED__; font-size: __FS_CAPTION__px; background: transparent;
}
QLabel#historyNameUser { color: #8FD3A8; font-size: __FS_SMALL__px;
                          font-weight: __WT_SEMIBOLD__; background: transparent; }
QLabel#historyNamePet { color: #9CC2FF; font-size: __FS_SMALL__px;
                         font-weight: __WT_SEMIBOLD__; background: transparent; }
QLabel#historyTextUser, QLabel#historyTextPet {
    color: __FLOAT_TEXT__; font-size: __FS_BODY__px;
    background: rgba(255, 255, 255, 16);
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: __RD_M__px; padding: 8px 12px;
}
QLabel#historyTextPet { background: rgba(201, 100, 66, 40); border-color: rgba(201, 100, 66, 80); }
QLabel#sessionHeader { color: __FLOAT_MUTED__; font-size: __FS_CAPTION__px;
                        background: transparent; padding: 4px 2px; }
QPushButton#historyItemBtn { background: transparent; border: none;
                              color: __FLOAT_MUTED__; border-radius: __RD_S__px;
                              padding: 1px 7px; font-size: __FS_CAPTION__px; }
QPushButton#historyItemBtn:hover { background: rgba(255, 255, 255, 26); color: __FLOAT_TEXT__; }
QListWidget#historyList { background: transparent; border: none; padding: 0; }
QListWidget#historyList::item { background: transparent; border: none;
                                 padding: 0; margin-bottom: 10px; }
QListWidget#historyList::item:selected { background: transparent; }
QWidget#historyItem { background: transparent; border-radius: __RD_M__px; }
QWidget#historyItem:hover { background: rgba(255, 255, 255, 12); }
QLabel#historyIcon { background: transparent; }

/* 聊天记录面板：实色底，避免透出桌面和终端日志；气泡按左右分栏区分角色 */
QWidget#historyPanel { background: __SURFACE__; border: 1px solid __BORDER_STRONG__; }
QWidget#historyPanel QLabel#historyTitle { color: __TEXT__; }
QWidget#historyPanel QLabel#historyCount { color: __TEXT3__; }
QLabel#historyTextUser {
    background: __ACCENT_SOFT__; color: __TEXT__;
    border: 1px solid __ACCENT_LINE__;
}
QLabel#historyTextPet {
    background: __SURFACE2__; color: __TEXT__;
    border: 1px solid __BORDER__;
}
QScrollArea#settingsScroll { background: transparent; border: none; }

/* ============================================================
   14. 设置窗口：左分类导航 + 右分页内容（桌面端双栏）
   ============================================================ */
QWidget#settingsShell { background: __SURFACE__; border: 1px solid __BORDER__;
                        border-radius: __RD_XL__px; }
QWidget#settingsHeader { background: transparent; }
QWidget#settingsPanel { background: transparent; }
QWidget#settingsPage { background: transparent; }
QStackedWidget#settingsPages { background: transparent; }
QWidget#settingsFooter { background: transparent;
                         border-top: 1px solid __BORDER__;
                         border-bottom-left-radius: __RD_XL__px;
                         border-bottom-right-radius: __RD_XL__px; }
QLabel#settingsHeading { color: __TEXT__; font-size: __FS_TITLE__px;
                         font-weight: __WT_SEMIBOLD__; background: transparent; }
QLabel#settingsPageDesc { color: __TEXT3__; font-size: __FS_CAPTION__px;
                          background: transparent; }
/* 左侧导航：比面板深一档，选中项只提亮表面，不用整块强调色 */
QListWidget#settingsNav { background: __BG__; border: none;
                          border-right: 1px solid __BORDER__;
                          border-top-left-radius: __RD_XL__px;
                          border-bottom-left-radius: __RD_XL__px;
                          padding: 10px 0; outline: none; font-size: __FS_SMALL__px; }
QListWidget#settingsNav::item { color: __TEXT2__; border-radius: __RD_M__px;
                                margin: 2px 10px; padding: 7px 10px; }
QListWidget#settingsNav::item:hover { background: __SURFACE2__; color: __TEXT__; }
QListWidget#settingsNav::item:selected { background: __SURFACE2__;
                                         color: __TEXT__; font-weight: __WT_MEDIUM__; }
QWidget#settingsCard { background: __SURFACE2__; border: 1px solid __BORDER__;
                       border-radius: __RD_L__px; }
QWidget#settingsCard QLineEdit, QWidget#settingsCard QComboBox,
QWidget#settingsCard QTextEdit {
    background: __SURFACE__; border: 1px solid __BORDER__;
}
QWidget#settingsCard QLineEdit:focus, QWidget#settingsCard QComboBox:focus {
    border-color: __ACCENT__;
}
QLabel#settingsSection { color: __TEXT__; font-size: __FS_BODY__px;
                         font-weight: __WT_SEMIBOLD__; background: transparent; }
QLabel#settingsFieldLabel { color: __TEXT2__; font-size: __FS_SMALL__px;
                            background: transparent; }
QLabel#settingsHint { color: __TEXT3__; font-size: __FS_CAPTION__px;
                      background: transparent; }
QLabel#aiStatus { color: __TEXT3__; font-size: __FS_CAPTION__px;
                  background: transparent; }
/* 卡片里的次级按钮：实心底，和卡片表面拉开一档 */
QPushButton#settingsAction { background: __SURFACE__; color: __TEXT__;
                             border: 1px solid __BORDER__;
                             border-radius: __RD_M__px; padding: 6px 13px;
                             font-size: __FS_SMALL__px; }
QPushButton#settingsAction:hover { background: __HOVER__; color: __TEXT__;
                                   border-color: __BORDER_STRONG__; }
QPushButton#settingsAction:checked { background: __ACCENT_SOFT__;
                                     border-color: __ACCENT_LINE__; }
QPushButton#settingsButton { background: __INK__; color: __INK_TEXT__;
                             border: 1px solid __INK__; border-radius: __RD_M__px;
                             padding: 7px 16px; font-weight: __WT_MEDIUM__;
                             font-size: __FS_SMALL__px; }
QPushButton#settingsButton:hover { background: __ACCENT__;
                                   border-color: __ACCENT__; color: __ACCENT_TEXT__; }
QLabel#planSteps { color: __FLOAT_TEXT__; font-size: __FS_BODY__px;
                   background: transparent; }
QPushButton#planQuit { background: transparent; color: __FLOAT_MUTED__;
                       border: none; padding: 4px 10px;
                       font-size: __FS_SMALL__px; }
QPushButton#planQuit:hover { color: __BAD__; }

/* ===== 授权浮层卡（读本机文件前的那次点头）===== */
QLabel#grantTitle { color: __FLOAT_TEXT__; font-size: __FS_LEAD__px;
                    font-weight: __WT_SEMIBOLD__; background: transparent; }
QLabel#grantPath { color: __FLOAT_TEXT__; font-family: __MONO_STACK__;
                   font-size: __FS_SMALL__px; background: transparent; }
QLabel#grantHint { color: __FLOAT_MUTED__; font-size: __FS_BODY__px;
                   background: transparent; }
QLabel#grantNote { color: __FLOAT_MUTED__; font-size: __FS_CAPTION__px;
                   background: transparent; padding: 1px 2px; }
QLabel#grantCountdown { color: __WARN__; font-size: __FS_CAPTION__px;
                        background: transparent; padding-top: 2px; }
QPushButton#grantFile, QPushButton#grantTree {
    background: rgba(255, 255, 255, 16); color: __FLOAT_TEXT__;
    border: 1px solid __FLOAT_BORDER__; border-radius: __RD_M__px;
    padding: 6px 12px; font-size: __FS_SMALL__px; text-align: left;
}
QPushButton#grantFile:hover { background: rgba(255, 255, 255, 30); }
QPushButton#grantTree { border-color: __ACCENT__; color: __ACCENT_TEXT__;
                        background: __ACCENT__; }
QPushButton#grantTree:hover { background: __ACCENT_HOVER__; }
QPushButton#grantDeny { background: transparent; color: __FLOAT_MUTED__;
                        border: 1px solid __FLOAT_BORDER__;
                        border-radius: __RD_M__px; padding: 6px 12px;
                        font-size: __FS_SMALL__px; text-align: left; }
QPushButton#grantDeny:hover { color: __BAD__; border-color: __BAD__; }
/* 浮层里的 QLabel 默认继承全局深色文字会看不见，统一改成浮层文字色
   （设置窗口现在是实色表面，不在此列） */
QWidget#bubblePanel QLabel, QWidget#cardPanel QLabel, QWidget#historyPanel QLabel,
QWidget#inputPanel QLabel, QWidget#planCard QLabel, QWidget#grantCard QLabel,
QWidget#taskPanel QLabel {
    color: __FLOAT_TEXT__; background: transparent; }

/* ============================================================
   15. 桌宠右键菜单（ui/pet_menu.py）
   一张浮起的深色卡片：品牌头 + 一枚主操作 + 分组行 + 设置/退出收口。
   行默认无底无边，只有悬停才浮起；整卡只有主操作与「退出」两处上色。
   ============================================================ */
QWidget#petMenu { background: __FLOAT_BG2__;
                  border: 1px solid __FLOAT_BORDER__;
                  border-radius: __RD_XL__px; }
QLabel#petMenuBrand { color: __FLOAT_TEXT__; font-size: __FS_SUBTITLE__px;
                      font-weight: __WT_SEMIBOLD__; background: transparent; }
QLabel#petMenuTag { color: __FLOAT_MUTED__; font-size: __FS_MICRO__px;
                    background: transparent; }
QLabel#petMenuSection { color: __FLOAT_MUTED__; font-size: __FS_MICRO__px;
                        background: transparent; padding: 6px 10px 2px 10px; }
QFrame#petMenuRule { background: __FLOAT_BORDER__; border: none; }
QPushButton#petMenuRow {
    background: transparent; border: none; border-radius: __RD_M__px;
    color: __FLOAT_TEXT__; font-size: __FS_SMALL__px;
    text-align: left; padding: 0 10px;
}
QPushButton#petMenuRow:hover { background: rgba(255, 255, 255, 20); }
QPushButton#petMenuRow:pressed { background: rgba(255, 255, 255, 34); }
QPushButton#petMenuDanger {
    background: transparent; border: none; border-radius: __RD_M__px;
    color: #D98E7C; font-size: __FS_SMALL__px; text-align: left;
    padding: 0 10px;
}
QPushButton#petMenuDanger:hover { background: rgba(194, 85, 63, 54);
                                  color: #FFD9D6; }
QPushButton#petMenuPrimary {
    background: __ACCENT__; border: 1px solid __ACCENT__;
    border-radius: __RD_M__px; color: __ACCENT_TEXT__;
    font-size: __FS_SMALL__px; font-weight: __WT_MEDIUM__;
    text-align: left; padding: 0 10px;
}
QPushButton#petMenuPrimary:hover { background: __ACCENT_HOVER__;
                                   border-color: __ACCENT_HOVER__; }
"""


def _sub(p: dict, tpl: str) -> str:
    out = tpl
    for key, val in p.items():
        out = out.replace("__%s__" % key.upper(), str(val))
    for key, val in qss_tokens().items():
        out = out.replace(key, val)
    for key, val in WT.items():
        out = out.replace("__WT_%s__" % key.upper(), str(val))
    for key, val in SZ.items():
        out = out.replace("__FS_%s__" % key.upper(), str(val))
    for key, val in RD.items():
        out = out.replace("__RD_%s__" % key.upper(), str(val))
    return out


# ------------------------------------------------------------
# 当前主题状态 + 换肤回调
# ------------------------------------------------------------
_current = "light"
_callbacks = []


def get_theme() -> str:
    return _current


def palette(name: str = None) -> dict:
    return PALETTES[name or _current]


def T(key: str, name: str = None) -> str:
    """取当前主题的一个令牌值，例如 theme.T("ACCENT")。"""
    return str(palette(name)[key])


def Q(key: str, name: str = None):
    """令牌值转 QColor，给 QPainter 自绘用。

    QSS 认 rgba(r, g, b, a) 这种写法，QColor 在 Qt5 里不一定认，浮层背景
    又都是半透明的，所以这里自己解析一次。
    """
    from PyQt5.QtGui import QColor
    val = T(key, name).strip()
    if val.startswith("rgba("):
        r, g, b, a = (int(float(x)) for x in val[5:-1].split(","))
        return QColor(r, g, b, a)
    if val.startswith("rgb("):
        r, g, b = (int(float(x)) for x in val[4:-1].split(","))
        return QColor(r, g, b)
    return QColor(val)


def build_qss(p: dict) -> str:
    return _sub(p, TEMPLATE)


def on_theme_change(cb) -> None:
    """注册回调：cb(theme_name, palette)。窗口用它刷新非 QSS 的自绘内容。"""
    if cb not in _callbacks:
        _callbacks.append(cb)


def set_theme(name: str, app=None) -> str:
    """切主题并把全局样式表推给所有窗口；桌宠侧与工作台同步换肤。"""
    global _current
    if name not in PALETTES:
        name = "dark"
    _current = name
    p = PALETTES[name]
    if app is None:
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(build_qss(p))
    for cb in list(_callbacks):
        try:
            cb(name, p)
        except Exception:
            pass
    return name


def install(app, name: str = None) -> str:
    """main.py 建好 QApplication 后调用一次：装字体 + 装全局样式表。"""
    from .typography import install_app_fonts
    install_app_fonts(app)
    return set_theme(name or _current, app)
