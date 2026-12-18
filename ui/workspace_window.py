# -*- coding: utf-8 -*-
"""凌零 · 工作台：对标 WorkBuddy 深色风格的标准主窗口。

桌宠本体是紧凑的无边框角色（尺寸由 config.PET_SIZE 决定），适合常驻桌面；但它不适合读长回复、
看自我进化/轨迹表、翻交付清单。这里补一个真正的 QMainWindow，
外观对标 WorkBuddy：左侧品牌导航边栏（含版本、分组、
底部更新区）+ 主区顶部标题栏（标题 + 一句页面说明 + 一个带文字的刷新按钮）
+ 主区底部全局命令栏。界面只保留看得懂、点了有反馈的控件。

  * 标准窗口边框 + 系统最小化/最大化/关闭按钮，双击标题栏也能最大化；
  * 显眼的最大化 / 还原按钮，首次打开默认最大化；
  * 记住窗口尺寸、最大化状态、深浅色主题（默认深色，贴近截图风格）；
  * 关闭只隐藏窗口、不退出程序（托盘常驻），下次点开立刻回来；
  * 左侧导航五个页面，数据全部来自 Framework 的真实 Store，不放假数据。

数据口径：
  对话  -> fw.memory.history（信号 history_changed 自动刷新）
  自我进化 -> fw.memory.facts / fw.prefs.all() / fw.rules.all()
  轨迹  -> fw.trajectory.turns()/events()/summarize()
  交付  -> fw.tasks.deliveries
所有新能力都可能因降级而为 None，页面要给出友好提示而不是崩掉。
"""

import importlib.util
import os
import re
import sys
import threading
import time
from pathlib import Path

from PyQt5.QtCore import (
    Qt, QEvent, QObject, QSettings, QRect, QRectF, QSize, QThread, QTimer,
    QUrl, pyqtSignal, pyqtSlot)
from PyQt5.QtGui import (
    QBrush, QColor, QDesktopServices, QFontMetrics, QKeySequence, QPixmap,
    QTextDocument)

from .icons import icon, icon_label
from . import theme
from .backdrop import BackdropWidget, CoverHeader
from .effects import HoverLift
from PyQt5.QtWidgets import (
    QAbstractItemView, QActionGroup, QApplication, QButtonGroup, QDialog,
    QFileDialog, QFrame,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QSplitter, QStackedWidget, QStatusBar,
    QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTextBrowser,
    QToolButton, QVBoxLayout, QWidget,
)

from framework import config, evolve_memory
from framework.evolution import FAMILY_LABELS
from framework.preference import describe_item
from framework.utils import app_data_dir, logger, plain_text

VERSION = "v1.0.0"


class _ClickableImage(QLabel):
    """对话页里的图片缩略图：点一下在工作台内看大图。"""

    clicked = pyqtSignal()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


def _soft_break(text: str) -> str:
    """在超长无空格串（文件路径 / URL / 长 ID）里插入零宽空格。

    Qt 的 QLabel 换行只认单词边界（空格），一条没有空格的路径会被当成
    一个整体单词，既不会换行、又超出气泡宽度，最后几个字被横向裁掉。
    插零宽空格等于给这些长串制造合法的断行点，视觉上完全无痕。
    """
    return re.sub(r"[^\s]{41,}",
                  lambda m: "\u200b".join(
                      m.group(0)[i:i + 40]
                      for i in range(0, len(m.group(0)), 40)),
                  text)


# 附件拼进指令的写法：读一下 "C:/…/简历.pdf"。聊天框里只显示「附件 · 文件名」，
# 完整路径仍原样发给框架（授权与读取都要它），只是不再把一串路径糊在气泡里。
_FILE_CMD_RE = re.compile(r'^(?:读一下|分析一下)\s+"([^"]+)"\s*$')


def _pretty_user_text(text: str) -> str:
    """把用户消息里的「读一下 "长路径"」换成一行附件名，路径不占聊天框。"""
    lines = []
    for line in str(text or "").splitlines():
        m = _FILE_CMD_RE.match(line.strip())
        if m:
            name = os.path.basename(m.group(1).replace("\\", "/"))
            lines.append("附件 · %s" % (name or "已选文件"))
        else:
            lines.append(line)
    return "\n".join(lines)


class _FilePickerBridge(QObject):
    """网页「读本机文件」桥接到 Qt 原生文件选择框，拿完整路径。

    浏览器出于安全拿不到本地文件的真实路径（只给 fakepath），而读本机
    文件要走服务端的路径授权与解析，必须拿到完整路径；所以在内嵌的
    QWebEngineView 里挂一个 QWebChannel 对象，网页点按钮时调它的 pick()
    弹系统文件选择框，把选中文件的完整路径送回给网页。
    """

    def __init__(self, workspace):
        super().__init__(workspace)
        self._workspace = workspace

    @pyqtSlot(result=str)
    def pick(self) -> str:
        path, _ = QFileDialog.getOpenFileName(
            self._workspace, "选择要读取的本机文件", "", "所有文件 (*.*)")
        return path or ""


def _wrapped_text_height(font, text: str, width: int) -> int:
    """精确测量文本在给定宽度下换行后的高度（像素）。

    QFontMetrics.boundingRect 对含换行的多行文本会少算行间距——它逐行
    用 ascent+descent 累加，而不是用 lineSpacing，行数一多误差就越滚越
    大，长回复的最后几行会被气泡底边拦腰截断。QTextDocument 按行距逐行
    排版，结果与 QLabel 实际渲染一致，是安全且准确的度量方式。
    """
    doc = QTextDocument()
    doc.setDefaultFont(font)
    doc.setDocumentMargin(0)
    doc.setTextWidth(max(1, width))
    doc.setPlainText(text)
    return int(doc.size().height())


# 开源项目没有在线更新通道，导航底部的按钮直接打开 releases 页看新版，
# 而不是假装「检查更新」后毫无反应。
REPO_RELEASES_URL = "https://github.com/hm-yep/L-Agent/releases"


PAGE_DEFS = [
    ("chat", "对话", "直接吩咐凌零；顶部可开多智能体与知识库，两者都在这一页"),
    ("evolve", "自我进化",
     "凌零记住的一切：事实、喜好、踩坑经验，可按类型筛选、按内容搜索"),
    ("skills", "我的技能", "从文件或文件夹归纳出的可重放流程；重放时不再问模型"),
    ("trace", "执行轨迹", "每轮的状态哈希链、动作与失败；可生成时间线"),
    ("deliveries", "我的交付", "生成过的文档与图表，双击打开"),
    ("about", "关于与设置", "版本、数据位置、隐私与本机访问，以及执行轨迹入口"),
]

# 导航项使用矢量线框图标名（见 ui/icons.py），不再用廉价的系统 emoji 字符
_PAGE_ICONS = ["chat", "sparkle", "list", "trace", "deliveries", "about"]

# 不进左侧导航的页面：页面本身还在（栈里仍占位），只是不给它按钮。
# 执行轨迹是工程面板——状态哈希链、token、耗时、失败率，排障和面试讲故事时有用，
# 但摆在主界面上会让整个产品看起来像调试器。入口收在「关于与设置」里。
HIDDEN_IN_NAV = ("trace",)


def page_index(key: str) -> int:
    """按 key 找页面下标。

    页面顺序会变（「自我进化」就是偏好页与规则页合并出来的），所以任何
    「跳到某页」的地方都该问这里，而不是写死 5 这种数字——写死的数字
    不会报错，只会静静地打开别的页。
    """
    for i, page in enumerate(PAGE_DEFS):
        if page[0] == key:
            return i
    return 0

# 「按钮都做什么」的唯一出处：关于页的卡片和完整使用说明对话框都读这份，
# 改按钮时只改这里，界面与说明书不会各说一套。
OPERATION_ROWS = (
    "新建对话：多开一条对话，旧的留在标签里随时切回来（不再清空记录）",
    "刷新本页：重新读取本机数据，刷新当前页的表格与统计",
    "主题：切深色 / 浅色，工作台与桌宠浮层一起换肤",
    "最大化：铺满 / 还原窗口；回桌宠：隐藏本窗口但不退出程序",
    "查看更新：打开 GitHub Releases 页，开源项目需手动拉取代码",
    "圆形发送按钮（或回车）：把指令交给凌零执行",
    "能力默认全开：事件轨迹、偏好学习、自我进化、计划依赖图、契约校验都常开，"
    "关于页不再提供开关",
    "自我进化页：事实、喜好、踩坑经验合成一张记忆列表，可按类型筛选、可搜索；"
    "「导出记忆…」存成一个文件，另一台电脑上「导入记忆…」就继承了（重复导入不会翻倍）",
    "授权卡三个按钮：「只读这一个」只放开当前文件；「允许整个文件夹（本次会话）」"
    "放开整棵子树；「拒绝」不读。三者都只在本次运行有效，重启后失效",
    "关于页「撤销全部本机访问」：一次收回本次放开的路径，再读同一路径会重新弹卡",
    "对话页顶部「多智能体 / 知识库」两枚开关：点亮就走多智能体编排、或先查知识库；"
    "右边「管理」可把文件入库、清空知识库",
    "输入栏左边的附件按钮：「选择文件…」可多选、「选择文件夹…」加整个目录；"
    "也可以把文件直接拖进输入栏，或复制文件 / 截图后按 Ctrl+V 粘贴（图片直接发送即看图）",
    "关于页「打开执行轨迹」：工程面板（事件、动作、失败、状态哈希链），"
    "不占左侧导航，需要时从关于页进；那一页可生成并打开时间线网页",
    "对话页「新建对话 / 删除当前」：多开几路对话，切回来记录还在；"
    "撤销、待办、提醒、工作流、日志由凌零按需自己做，界面上不再单列入口",
)


def _cell(text) -> QTableWidgetItem:
    item = QTableWidgetItem("" if text is None else str(text))
    item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
    return item


def _icon_palette(name: str):
    """该主题下的图标取色：正文区用 TEXT，导航区用 NAV_TEXT。"""
    p = theme.palette(name)
    return p["TEXT"], p["NAV_TEXT"]


def _repolish(widget):
    """改了 role 这类动态属性后必须重新 polish，QSS 才会按新属性取色。"""
    st = widget.style()
    st.unpolish(widget)
    st.polish(widget)


def _polish_native_frame(widget) -> None:
    """去掉 Windows 给窗口画的那圈 1px 边框（深色界面上就是一条白边）。

    Win11 默认会在客户区外描一圈系统边框（激活时取主题色、失焦时浅灰），
    Qt 的 QSS 管不到它，只能通过 DWM 的 DWMWA_BORDER_COLOR 设成
    DWMWA_COLOR_NONE。顺带把系统标题栏切成深色，避免浅色标题栏和深色
    界面撞色。Win10 不认识这两个属性，调用失败就静默跳过。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        border = ctypes.c_uint(0xFFFFFFFE)      # DWMWA_COLOR_NONE
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 34,
                                  ctypes.byref(border), ctypes.sizeof(border))
        dark = ctypes.c_int(1 if theme.get_theme() == "dark" else 0)
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20,
                                  ctypes.byref(dark), ctypes.sizeof(dark))
    except Exception:      # noqa: BLE001 老系统没有这些属性，忽略即可
        pass


# stepDetail 的 QSS padding-left（ui/theme.py 里那条），量高度时要减掉
_STEP_DETAIL_PAD = 14


class _ClickLabel(QLabel):
    """可点的标签：思考过程里每个步骤的主文字用它，点开看全文。

    QLabel 没有 clicked 信号，套一层 QPushButton 又会带上一整套按钮样式与
    内边距（和这排步骤的排版对不上），所以只补一个信号。
    """

    clicked = pyqtSignal()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


def _add_step_row(box, stage: str, detail: str = "", count: int = 1,
                  live: bool = False):
    """往步骤列表里加一步：主文字一行 + 弱化细节一行。

    刻意用两个 QLabel 直接进布局，不套内嵌 QWidget：QWidget 的 sizeHint
    要等内部布局 activate 才有效，父布局先按 0 高分配，连续几步会叠在
    一起（实测第三行直接压在第二行上）。QLabel 的 sizeHint 立刻可用。

    返回 (主文字, 细节)；细节可能为 None。
    """
    head = _ClickLabel(("●  " if live else "●  ") + stage +
                       ("   ×%d" % count if count > 1 else ""))
    head.setObjectName("stepStageLive" if live else "stepStage")
    head.setTextFormat(Qt.PlainText)
    head.setWordWrap(True)
    box.addWidget(head)
    sub = None
    if detail:
        sub = QLabel(detail)
        sub.setObjectName("stepDetail")
        sub.setTextFormat(Qt.PlainText)
        sub.setWordWrap(True)
        box.addWidget(sub)
    return head, sub


# 折叠头的汇总口径：动作标签 →（动词, 单位）。主流 Agent 的折叠头写的是
# 「读取 2 个文件，搜索 1 次」，不是「执行 3 步」——条数看不出干了什么。
_STEP_SUMMARY_UNITS = {
    "读取资料": ("读取", "份资料"), "读取文件": ("读取", "个文件"),
    "生成文档": ("生成", "份文档"), "改写文档": ("改写", "份文档"),
    "写入文件": ("写入", "个文件"), "列出目录": ("列目录", "次"),
    "联网搜索": ("搜索", "次"), "查找应用": ("查找", "个应用"),
    "打开应用": ("打开", "个应用"), "截取屏幕": ("截屏", "次"),
    "识别屏幕内容": ("看屏", "次"), "定位屏幕控件": ("定位", "次"),
    "设置提醒": ("设提醒", "条"), "添加待办": ("加待办", "条"),
    "完成待办": ("完成待办", "条"), "查看待办": ("看待办", "次"),
    "生成任务计划": ("拆计划", "份"), "保存技能": ("存技能", "个"),
    "重放技能": ("跑技能", "个"), "运行工作流": ("跑工作流", "个"),
    "撤销上一轮": ("撤销", "次"), "分析表格": ("分析表", "份"),
    "整理工作日志": ("记日志", "条"), "记入长期记忆": ("记记忆", "条"),
    "调整音量": ("调音量", "次"),
}


class _StepCard(QWidget):
    """折叠的思考过程：一条步骤时间轴，而不是一串打勾的流水账。

    主流 Agent 的思考区都是「可折叠头 + 每步一行：状态点 / 做了什么 /
    细节弱一档」；以前这里是一条条「✓ 阶段 · 细节 ×2」挤在 520px 的卡里，
    字小、行挤、没有层次，看着就像日志。现在：整行可点折叠，步骤分主副
    两级文字，重复次数做成小徽章，宽度跟着气泡走。
    """

    def __init__(self, steps, parent=None):
        super().__init__(parent)
        self.setObjectName("stepCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMaximumWidth(560)
        self.setMinimumWidth(340)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

        rows = []
        for step in steps:
            if not isinstance(step, dict):
                continue
            stage = str(step.get("stage") or "").strip()
            if not stage:
                continue
            rows.append((stage,
                         str(step.get("detail") or "").strip(),
                         int(step.get("count") or 1),
                         str(step.get("full") or "").strip()))
        self._step_count = len(rows)
        # 折叠头里给一句「这一轮做了什么」的汇总，像主流 Agent 的
        # 「读取 2 份资料，生成 1 份文档」，不用展开也知道干了什么。
        # 同动词同单位的动作合并计数（读资料 + 读文件都算「读取」）。
        counts = {}
        order = []
        for stage, detail, count in [(r[0], r[1], r[2]) for r in rows]:
            if stage != "执行动作" or not detail:
                continue
            label = detail.split(" · ", 1)[0]
            verb, unit = _STEP_SUMMARY_UNITS.get(label, (label, ""))
            key = (verb, unit)
            if key not in counts:
                counts[key] = 0
                order.append(key)
            counts[key] += count
        self._action_summary = [(verb, unit, counts[(verb, unit)])
                                for verb, unit in order]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 7, 12, 10)
        layout.setSpacing(7)

        self._toggle = QPushButton(self._head_text(True))
        self._toggle.setObjectName("stepHead")
        self._toggle.setCheckable(True)
        self._toggle.setChecked(True)
        self._toggle.setCursor(Qt.PointingHandCursor)
        layout.addWidget(self._toggle)

        # 步骤行直接进卡片布局：再套一个中间 QWidget 的话，它的 sizeHint
        # 在内部布局 activate 前是 0，折叠卡会把几行压在一起（实测重叠）。
        self._rows = []
        self._row_meta = []
        for stage, detail, count, full in rows:
            head, sub = _add_step_row(layout, stage, detail, count)
            if sub is not None:
                self._rows.append(sub)
            self._rows.append(head)
            meta = {"head": head, "sub": sub, "base": head.text(),
                    "digest": detail, "full": full,
                    # 有全文的步骤默认只显示摘要（点开才看全部）；
                    # 没有全文的步骤默认就是展开的，点一下改成收起。
                    "expanded": len(full) <= len(detail)}
            # 每一步单独可点：模型思考点开看全文，普通步骤点一下收起这一行
            head.clicked.connect(
                lambda _p=None, i=len(self._row_meta): self._toggle_row(i))
            self._row_meta.append(meta)
            self._decorate(meta)
        self._toggle.toggled.connect(self._on_toggle)
        self._fit_rows()

    @staticmethod
    def _size_label(count: int) -> str:
        return ("%.1fk 字" % (count / 1000.0)) if count >= 1000 else \
            ("%d 字" % count)

    def _decorate(self, meta: dict) -> None:
        """给可点的那一步补上展开 / 收起的提示；不给提示就看不出能点。"""
        head = meta["head"]
        if meta["sub"] is None:
            return
        if len(meta["full"]) > len(meta["digest"]):
            suffix = ("   ⌃ 收起全文" if meta["expanded"] else
                      "   ⌄ 展开全文 · %s" % self._size_label(len(meta["full"])))
        else:
            suffix = "   ⌃ 收起" if meta["expanded"] else "   ⌄ 展开"
        head.setText(meta["base"] + suffix)
        head.setCursor(Qt.PointingHandCursor)

    def _toggle_row(self, index: int) -> None:
        """点某一步：有全文就在「摘要 / 全文」之间切，没全文就收起这一行。"""
        meta = self._row_meta[index]
        sub = meta["sub"]
        if sub is None:
            return
        meta["expanded"] = not meta["expanded"]
        if len(meta["full"]) > len(meta["digest"]):
            sub.setText(meta["full"] if meta["expanded"] else meta["digest"])
            sub.setVisible(True)     # 摘要和全文都要看得见，只是长短不同
        else:
            sub.setVisible(meta["expanded"])
        self._decorate(meta)
        self._fit_rows()
        self.updateGeometry()      # 高度变了，外层滚动区要跟着重排

    def _fit_rows(self, width: int = 0) -> None:
        """按当前宽度把每段细节文字的高度算死。

        细节是自动换行的 QLabel，它外面套着三层（卡片 → 气泡列 → 滚动区），
        heightForWidth 传不过去：实测一段四五行的推理只分到两行高，最后一
        行被卡片底边拦腰截断。这里用 QTextDocument 按真实宽度量高度，和
        气泡的 _fit_bubble 是同一套办法。
        """
        self.ensurePolished()      # 先让 QSS 的字号生效，否则量的是默认字体
        # stepDetail 在 QSS 里带 padding-left: 14px，可用文本宽要再减这一截，
        # 不减就会按「更宽」去量、少算一行（实测正好差一行）
        box = max(120, (width or self.width()) - 24)
        for meta in getattr(self, "_row_meta", []):
            head = meta["head"]
            head.ensurePolished()
            head_h = _wrapped_text_height(head.font(), head.text(), box)
            if head.height() != head_h + 2:
                head.setFixedHeight(head_h + 2)
            sub = meta["sub"]
            if sub is None:
                continue
            sub.ensurePolished()     # 每个标签的 QSS 字号可能和卡片不同
            height = _wrapped_text_height(sub.font(), sub.text(),
                                          box - _STEP_DETAIL_PAD)
            if sub.height() != height + 4:
                sub.setFixedHeight(height + 4)

    def resizeEvent(self, event):
        # 宽度一变，换行行数就变；不重算高度就会截掉最后一行
        super().resizeEvent(event)
        self._fit_rows(event.size().width())

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_rows)

    def _head_text(self, expanded: bool) -> str:
        head = "%s  思考过程 · %d 步" % ("▾" if expanded else "▸",
                                        self._step_count)
        if self._action_summary:
            bits = []
            for verb, unit, n in self._action_summary[:2]:
                bits.append("%s %d %s" % (verb, n, unit) if unit
                            else "%s ×%d" % (verb, n))
            head += "  ·  " + "，".join(bits)
            if len(self._action_summary) > 2:
                head += " 等 %d 类" % (len(self._action_summary) - 2)
        return head

    def _on_toggle(self, checked: bool):
        # 整卡折叠时，每步自己的收起状态要保住：重新展开后该收的还是收着
        for meta in self._row_meta:
            meta["head"].setVisible(checked)
            sub = meta["sub"]
            if sub is not None:
                sub.setVisible(checked and meta["expanded"])
        self._toggle.setText(self._head_text(checked))


class _TagDelegate(QStyledItemDelegate):
    """类型列画成一枚圆角标签（小卡片），而不是一块直角色块。

    只改绘制、不改数据：表格的行列结构与选中/删除逻辑照旧，测试读到的
    仍是同一份文字；但视觉上从「字体加颜色」变成有底、有边框、有内边距的
    胶囊，和页面里其他卡片是同一套语言。
    """

    def paint(self, painter, option, index):
        text = str(index.data(Qt.DisplayRole) or "")
        brush = index.data(Qt.ForegroundRole)
        color = brush.color() if isinstance(brush, QBrush) else QColor("#7aa2f7")
        painter.save()
        painter.setRenderHint(painter.Antialiasing, True)
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        width = min(option.rect.width() - 8,
                    max(46, metrics.horizontalAdvance(text) + 22))
        height = min(24, max(18, option.rect.height() - 8))
        x = option.rect.x() + max(4, (option.rect.width() - width) // 2)
        y = option.rect.y() + (option.rect.height() - height) // 2
        fill = QColor(color)
        fill.setAlpha(38)
        line = QColor(color)
        line.setAlpha(150)
        painter.setPen(line)
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(x, y, width, height),
                                height / 2, height / 2)
        painter.setPen(color)
        painter.drawText(QRectF(x, y, width, height), Qt.AlignCenter, text)
        painter.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        return QSize(size.width() + 20, max(34, size.height()))


class _ConfirmDialog(QDialog):
    """工作台自己的确认弹框：卡片语言、中文按钮。

    系统的 QMessageBox 是白底蓝问号 + 英文 Yes/No，和整套深色界面完全两个
    世界；这里用应用主题重画：图标 + 标题 + 说明 + 「要动的那个东西」
    （名字与条数），按钮写清后果（取消 / 删除这条对话）。
    """

    def __init__(self, parent, title: str, text: str,
                 item_title: str = "", item_note: str = "",
                 ok_text: str = "确定", cancel_text: str = "取消"):
        super().__init__(parent)
        self.setObjectName("confirmDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(430)

        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 16)
        v.setSpacing(12)

        head = QHBoxLayout()
        mark = QLabel("!")
        mark.setObjectName("confirmMark")
        mark.setAlignment(Qt.AlignCenter)
        mark.setFixedSize(28, 28)
        head.addWidget(mark)
        title_label = QLabel(title)
        title_label.setObjectName("confirmTitle")
        head.addWidget(title_label, 1)
        v.addLayout(head)

        body = QLabel(text)
        body.setObjectName("cardDesc")
        body.setWordWrap(True)
        v.addWidget(body)

        if item_title:
            card = QWidget()
            card.setObjectName("confirmItem")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(12, 9, 12, 9)
            cv.setSpacing(2)
            name = QLabel(item_title)
            name.setObjectName("confirmItemTitle")
            name.setWordWrap(True)
            cv.addWidget(name)
            if item_note:
                note = QLabel(item_note)
                note.setObjectName("confirmItemNote")
                cv.addWidget(note)
            v.addWidget(card)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        cancel = QPushButton(cancel_text)
        cancel.setObjectName("ghostButton")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        ok = QPushButton(ok_text)
        ok.setProperty("role", "danger")
        ok.setCursor(Qt.PointingHandCursor)
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        v.addLayout(row)

    @classmethod
    def ask(cls, parent, title: str, text: str, **kwargs) -> bool:
        return cls(parent, title, text, **kwargs).exec_() == QDialog.Accepted


class _PlanAskCard(QWidget):
    """工作台内的计划确认卡：列出步骤，就地开始/取消。"""

    def __init__(self, steps, on_confirm, on_cancel, parent=None):
        super().__init__(parent)
        self.setObjectName("planCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(6)

        title = QLabel("任务计划（待确认）")
        title.setObjectName("planCardTitle")
        layout.addWidget(title)

        for index, step in enumerate(list(steps)[:12], start=1):
            row = QLabel(f"{index}. {step}")
            row.setObjectName("planCardStep")
            row.setTextFormat(Qt.PlainText)
            row.setWordWrap(True)
            layout.addWidget(row)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        start = QPushButton("开始执行")
        start.setObjectName("planStart")
        start.setCursor(Qt.PointingHandCursor)
        cancel = QPushButton("取消")
        cancel.setObjectName("planCancel")
        cancel.setCursor(Qt.PointingHandCursor)
        buttons.addWidget(start)
        buttons.addWidget(cancel)
        buttons.addStretch()
        layout.addLayout(buttons)

        start.clicked.connect(on_confirm)
        cancel.clicked.connect(on_cancel)


class _VoiceTranscribeWorker(QThread):
    """把一段 WAV 交给 framework.voice_input 转写，不阻塞界面。

    识别在独立子进程里跑（见 framework/voice_input.py 顶部注释），
    这里只是等结果；失败把原因原样带回界面提示。
    """

    done = pyqtSignal(str, str)   # (识别文本, 失败原因)

    def __init__(self, wav: bytes, parent=None):
        super().__init__(parent)
        self._wav = wav

    def run(self):
        try:
            from framework import voice_input
            text = voice_input.transcribe_bytes(
                self._wav, suffix=".wav", language="zh")
            self.done.emit(text or "", "")
        except Exception as e:  # noqa: BLE001 失败要在界面上说清楚
            self.done.emit("", str(e)[:400])


class _KbBridge(QObject):
    """知识库任务 → 界面的信号桥。

    知识库跑在独立子进程里（与主进程的原生库隔离），调用可能受入库文件
    数量影响。把它放在界面线程里调，点一下「知识库」开关就是一整窗口
    假死，用户只能看到一堆网络重试日志——这就是「点知识库报错」。
    所以任务一律走后台 daemon 线程，结果用信号排队回主线程再改控件。
    """

    job_done = pyqtSignal(str, object, str)   # (op, 结果 dict, 失败原因)


def _kb_do(op: str, paths=None, text: str = ""):
    """后台线程里执行一次知识库操作，返回 (结果 dict, 失败原因)。

    只依赖 rag_client，不碰任何 Qt 控件：控件更新由信号回到主线程做。
    """
    try:
        from framework import rag_client
        if op == "count":
            n = int(rag_client.count())
            return {"count": n}, ("" if n >= 0 else "子进程未就绪")
        if op == "search":
            hits = rag_client.search(text, top_k=3)
            return {"ctx": rag_client.format_context(hits) if hits else ""}, ""
        if op == "add_files":
            added, failed = 0, []
            for path in list(paths or []):
                try:
                    added += int(rag_client.add_file(path) or 0)
                except Exception as e:      # noqa: BLE001 单个文件失败不影响其余
                    failed.append("%s（%s）" % (os.path.basename(path), e))
            return {"added": added, "failed": failed}, ""
        if op == "reset":
            rag_client.reset()
            return {}, ""
    except Exception as e:      # noqa: BLE001 缺依赖/子进程崩溃都要说清原因
        return {}, str(e)[:200]
    return {}, "未知的知识库操作：%s" % op


class _MultiAgentWorker(QThread):
    """在后台跑「规划 → 执行 → 审查」编排，不冻界面。

    这条链路一次要发十几次模型请求（拆步骤 + 每步执行 + 每步审查），
    放在主线程里点一下就整窗卡住；结果原样带回界面，由对话流按步骤展示。
    """

    done = pyqtSignal(dict)   # orchestrator.run 的返回
    failed = pyqtSignal(str)  # 失败原因

    def __init__(self, task: str, parent=None):
        super().__init__(parent)
        self._task = task

    def run(self):
        try:
            from framework.multi_agent import get_orchestrator
            self.done.emit(get_orchestrator().run(self._task) or {})
        except Exception as e:  # noqa: BLE001 失败要在界面上说清楚
            self.failed.emit(str(e)[:400])


class WorkspaceWindow(QMainWindow):
    """可最大化的主工作台。关闭 = 隐藏，程序继续留在托盘。"""

    workspace_closed = pyqtSignal()
    settings_requested = pyqtSignal()
    quit_requested = pyqtSignal()

    # ---- 附件图标分类后缀表（按 文件类型 自动换图标）----
    ATT_IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".ico"}
    ATT_DOC = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
               ".txt", ".md", ".csv", ".rtf", ".wps"}
    ATT_CODE = {".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".hpp",
                ".go", ".rs", ".html", ".css", ".sql", ".json", ".yaml",
                ".yml", ".sh", ".xml"}
    ATT_ARCHIVE = {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"}
    ATT_AUDIO = {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"}
    ATT_VIDEO = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv"}
    # 附件缩略图只解这么多字节的图，超了就退回普通图标（见 _add_attachment）
    THUMB_MAX_BYTES = 12 * 1024 * 1024

    def __init__(self, fw, parent=None, settings_path: str = None):
        super().__init__(parent)
        self.fw = fw
        self.setWindowTitle("工作台")
        # 标准窗口：保留系统标题栏与最小化/最大化/关闭按钮
        self.setWindowFlags(Qt.Window)
        self.setMinimumSize(960, 600)
        self.resize(1180, 780)

        self._settings = QSettings(
            settings_path or os.path.join(app_data_dir(), "workspace.ini"),
            QSettings.IniFormat)
        # 默认浅色（象牙纸 + 油彩底纹）：这套界面语言在浅色下最能立住，
        # 深色主题完整保留（右上角「主题」一键切换，选择会被记住）
        self._theme = self._settings.value("theme", "light") or "light"
        if self._theme not in ("light", "dark"):
            self._theme = "dark"
        self._max_state = False
        self._first_open = True
        self._timeline_path = os.path.join(app_data_dir(), "timeline.html")
        # 记录「按钮 -> 图标名」，主题切换时统一重新着色（矢量图标随主题变色）
        self._icon_buttons = {}

        # 附件列表内存缓存（文件 / 文件夹都放这里）
        self._attached_files = []
        # 知识库任务（查块数 / 检索 / 入库 / 清空）一律后台跑，见 _run_kb_job
        self._kb_job_cb = None
        self._kb_pending_text = ""
        self._kb_bridge = _KbBridge(self)
        self._kb_bridge.job_done.connect(self._on_kb_job_done)
        # 指令发出到回复落进历史之间：底栏常亮「正在思考」
        self._awaiting_reply = False
        # 对话流里的「正在思考」占位气泡（回复到达或超时后移除）
        self._thinking_row = None
        self._thinking_label = None
        self._thinking_timer = None
        self._thinking_dots = 0
        self._thinking_steps_box = None
        self._turn_steps = []
        self._pending_plan_steps = None

        # 拖窗口/最大化时 resizeEvent 会连续触发几十次，每次都重排全部气泡
        # 实测 25ms/次（60 条历史），拖起来就是一顿一顿的。这里改成防抖：
        # 等尺寸稳定 80ms 再排一次。
        self._refit_timer = QTimer(self)
        self._refit_timer.setSingleShot(True)
        self._refit_timer.setInterval(80)
        self._refit_timer.timeout.connect(self._refit_bubbles)
        self._refit_width = 0

        # 对话流增量渲染：记住每条消息渲染出来的控件，只有「尾部追加」或
        # 「前面滚出去几条」时才增删差分。否则每来一条消息就把 60 个气泡
        # 全部销毁重建，实测 120ms/次，正好卡在模型刚回复完的那一刻。
        self._msg_entries = []
        self._rendered_day = None
        self._evidence_row = None
        self._plan_card_row = None

        self._build_ui()
        self._connect_framework()
        self._restore_state()
        self._apply_theme(self._theme)
        self.switch_page(page_index("chat"))

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(4000)
        self._status_timer.timeout.connect(self._refresh_status)
        # 框架推送处理阶段：在「正在思考」气泡里逐步展示
        if hasattr(self.fw, "step_changed"):
            self.fw.step_changed.connect(self._on_agent_step)
        if hasattr(self.fw, "plan_requested"):
            self.fw.plan_requested.connect(self._on_plan_requested)
        if hasattr(self.fw, "skill_draft_ready"):
            self.fw.skill_draft_ready.connect(self._on_skill_draft)
        self._status_timer.start()

    # ------------------------------------------------------------
    # 统一反馈：任何按钮操作都要在状态栏右侧留下一句看得见的结果
    # ------------------------------------------------------------
    def _notify(self, message: str, ok: bool = True):
        self._feedback.setText(("✓  " if ok else "!  ") + message)
        self._feedback.setProperty("role", "good" if ok else "bad")
        _repolish(self._feedback)
        self._feedback_timer.start(6000)

    def _confirm(self, title: str, message: str, detail: str = "") -> bool:
        """不可逆操作统一确认；单独成方法便于离屏测试替换。"""
        text = message + (("\n\n" + detail) if detail else "")
        return _ConfirmDialog.ask(self, title, text, ok_text="确定")

    def _emit_or_notify(self, signal, ok_text: str, empty_text: str):
        """信号没人接收时如实提示，而不是让按钮点了像死了一样。"""
        try:
            connected = self.receivers(signal) > 0
        except Exception:      # noqa: BLE001 个别 PyQt 版本签名不同，退化为直接发射
            connected = True
        if not connected:
            self._notify(empty_text, ok=False)
            return
        signal.emit()
        self._notify(ok_text)

    def _refresh_page_if_built(self, key: str):
        """别的页触发的顺手刷新：这页还没建就别为刷新它先去建。

        （开关、撤销授权、换肤都会顺带刷新另一页；懒加载下那页可能压根
        还没构建，等它真正被切换出来时 refresh_current 会照常刷一次。）
        """
        refresh = self._page_refresh.get(key)
        if not refresh:
            return
        try:
            refresh()
        except Exception as e:      # noqa: BLE001 单页异常不拖垮整个窗口
            logger.warning(f"[Workspace] 刷新 {key} 页失败: {e}")

    def _refresh_page_with_feedback(self):
        self.refresh_current()
        self._notify("已刷新「%s」" % PAGE_DEFS[self._stack.currentIndex()][1])

    def _open_repo(self):
        """开源项目没有在线更新器：如实打开 releases 页让用户自己看版本。"""
        try:
            QDesktopServices.openUrl(QUrl(REPO_RELEASES_URL))
            self._notify("已在浏览器打开 GitHub Releases 更新页")
        except Exception as e:      # noqa: BLE001
            logger.warning(f"[Workspace] 打开项目更新页失败: {e}")
            self._notify("打开更新页失败：%s" % e, ok=False)

    # ------------------------------------------------------------
    # 构建界面
    # ------------------------------------------------------------
    def _build_ui(self):
        # 底层用自绘的纸感底纹（见 ui/backdrop.py）：纯色大面积填满就是廉价感的来源
        central = BackdropWidget(self)
        central.setObjectName("central")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_nav())

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)
        rv.addWidget(self._build_topbar())

        self._stack = QStackedWidget()
        self._stack.setObjectName("pageStack")
        self._page_widgets = {}
        self._page_refresh = {}
        # 懒加载：构造时只建「对话」页，其余页先用空占位撑住栈下标，
        # 等真正切过去（或首次显示后的空闲预热）再建。以前六页全建，
        # 点开工作台要等一秒，这是最大的卡点。
        for key, _title, _hint in PAGE_DEFS:
            placeholder = QWidget()
            self._stack.addWidget(placeholder)
            self._page_widgets[key] = None
            self._page_refresh[key] = None
        self._ensure_page("chat")

        holder = QWidget()
        holder.setObjectName("contentShell")
        hv = QHBoxLayout(holder)
        sp = theme.SP
        hv.setContentsMargins(0, 0, 0, 0)
        hv.addWidget(self._stack)

        # 内容面板与画布之间留出呼吸：上面贴顶栏、下面与命令栏隔开
        shell_wrap = QWidget()
        sw = QHBoxLayout(shell_wrap)
        sw.setContentsMargins(sp["xxl"], 0, sp["xxl"], sp["l"])
        sw.addWidget(holder)
        rv.addWidget(shell_wrap, 1)

        self._cmd_bar = self._build_command_bar()
        rv.addWidget(self._cmd_bar)
        rv.addWidget(self._build_status())
        root.addWidget(right, 1)
        self.setCentralWidget(central)

    # ---------------- 左侧导航边栏 ----------------
    # 导航分组：只改「怎么分组 / 怎么排」，页面顺序仍以 PAGE_DEFS 为准。
    # 页签收到五个：对话 / 自我进化 / 我的技能 / 我的交付 + 关于与设置。
    NAV_SECTIONS = (
        ("常用", ("chat", "evolve", "skills", "deliveries")),
        ("系统", ("about",)),
    )

    def _build_nav(self) -> QWidget:
        nav = QWidget()
        nav.setObjectName("navPanel")
        nav.setFixedWidth(theme.DIM["nav_w"])
        v = QVBoxLayout(nav)
        v.setContentsMargins(theme.SP["m"], theme.SP["l"], theme.SP["m"],
                             theme.SP["m"])
        v.setSpacing(2)

        # 品牌区只靠排印：细描边角标 + 22px 大字 + 一行版本号。
        # 顶部导航位是最贵的广告位，放字号落差比放装饰图更耐看
        self._cover = CoverHeader("凌零", "桌面 AI 数字员工 · %s" % VERSION)
        self._brand = self._cover._title
        self._brand_sub = self._cover._sub
        v.addWidget(self._cover)
        v.addSpacing(theme.SP["s"])

        new_conv = QPushButton("  新建对话")
        new_conv.setObjectName("newConv")
        new_conv.setIcon(icon("plus", theme.T("INK_TEXT", self._theme), 16))
        new_conv.setIconSize(QSize(16, 16))
        new_conv.setCursor(Qt.PointingHandCursor)
        new_conv.setFixedHeight(theme.DIM["btn_h"])
        new_conv.clicked.connect(self._new_conversation)
        self._icon_buttons[new_conv] = ("plus", "ink")
        v.addWidget(new_conv)
        v.addSpacing(theme.SP["xs"])

        group = QButtonGroup(self)
        group.setExclusive(True)
        self._nav_group = group
        # 隐藏页（见 HIDDEN_IN_NAV）没有按钮，但下标要和 PAGE_DEFS 对齐，
        # 否则 switch_page(3) 会点到别人的按钮上。
        self._nav_buttons = [None] * len(PAGE_DEFS)
        self._nav_lifts = {}
        _text_color, nav_color = _icon_palette(self._theme)
        for section, keys in self.NAV_SECTIONS:
            label = QLabel(section)
            label.setObjectName("navSection")
            v.addWidget(label)
            for i, (key, title, _hint) in enumerate(PAGE_DEFS):
                if key in HIDDEN_IN_NAV:
                    continue
                if key not in keys:
                    continue
                btn = QPushButton("  " + title)
                btn.setObjectName("navButton")
                btn.setIcon(icon(_PAGE_ICONS[i], nav_color, 18))
                btn.setIconSize(QSize(18, 18))
                btn.setFixedHeight(theme.DIM["nav_item_h"])
                btn.setCheckable(True)
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda _checked, idx=i: self.switch_page(idx))
                self._icon_buttons[btn] = (_PAGE_ICONS[i], "nav")
                group.addButton(btn)
                v.addWidget(btn)
                self._nav_buttons[i] = btn
                # 选中项浮起、悬停扩散、按下收拢（未选中时投影是关的，零开销）
                self._nav_lifts[i] = HoverLift(
                    btn, rest=(16, 3, 30), lift=(24, 5, 44), press=(8, 1, 52))
        v.addStretch(1)

        # 分组区：本机数据计数（放导航底部，属于「状态」而不是「入口」）
        cap = QLabel("本机数据")
        cap.setObjectName("navGroupTitle")
        v.addWidget(cap)
        self._nav_groups = QLabel("")
        self._nav_groups.setObjectName("navGroupBody")
        self._nav_groups.setWordWrap(True)
        # 计数只是概览：鼠标悬停给一行完整运行状态摘要，数字对不上时能自证
        self._nav_groups.setToolTip("")
        v.addWidget(self._nav_groups)

        v.addWidget(self._build_nav_foot())
        return nav

    def _build_nav_foot(self) -> QWidget:
        """导航底部只留版本与更新入口。

        主题 / 最大化 / 回桌宠原来挤在这里，232px 宽的边栏放不下三个带文字
        按钮，「最大化」会被截成「最大」；它们已挪到顶栏，操作区只留一处。
        """
        foot = QWidget()
        foot.setObjectName("navFoot")
        h = QHBoxLayout(foot)
        h.setContentsMargins(0, theme.SP["s"], 0, 0)
        h.setSpacing(theme.SP["s"])
        note = QLabel("凌零 %s" % VERSION)
        note.setObjectName("navGroupTitle")
        h.addWidget(note)
        h.addStretch(1)
        upd_btn = QPushButton("查看更新")
        upd_btn.setObjectName("updateBtn")
        upd_btn.setCursor(Qt.PointingHandCursor)
        upd_btn.setToolTip(
            "打开 GitHub Releases 查看最新版本；开源项目需手动拉取代码更新")
        upd_btn.clicked.connect(self._open_repo)
        h.addWidget(upd_btn)
        return foot

    # ---------------- 主区顶部标题栏：说清这一页是干嘛的 ----------------
    def _build_topbar(self) -> QWidget:
        """标题 + 页面说明 + 本页唯一操作；窗口级操作（主题/最大化/回桌宠）也在这里。

        左侧是「页名 ／ 一句话说明」，右侧按「本页操作 ｜ 窗口操作」两组排布，
        中间用一条 1px 竖线分开，让用户一眼看出哪些按钮只影响这页。
        """
        bar = QWidget()
        bar.setObjectName("topBar")
        bar.setFixedHeight(theme.DIM["topbar_h"])
        h = QHBoxLayout(bar)
        h.setContentsMargins(theme.SP["xxl"], 0, theme.SP["xxl"], 0)
        h.setSpacing(theme.SP["s"])

        self._title = QLabel("对话")
        self._title.setObjectName("pageTitle")
        h.addWidget(self._title)
        self._page_hint = QLabel("")
        self._page_hint.setObjectName("pageSubtitle")
        self._page_hint.setWordWrap(False)
        h.addSpacing(theme.SP["m"])
        h.addWidget(self._sep())
        h.addSpacing(theme.SP["m"])
        h.addWidget(self._page_hint, 1)

        color = theme.T("TEXT2", self._theme)
        refresh = self._top_btn(h, "刷新本页", self._refresh_page_with_feedback,
                                "重新读取本机数据，刷新当前页的表格与统计")
        refresh.setIcon(icon("refresh", color, 15))
        self._icon_buttons[refresh] = ("refresh", "muted")

        h.addSpacing(theme.SP["xs"])
        h.addWidget(self._sep())
        h.addSpacing(theme.SP["xs"])

        self._theme_btn = self._top_btn(h, "主题", self.toggle_theme,
                                        "切换深色 / 浅色主题（全局同步换肤）")
        self._maximize_btn = self._top_btn(h, "最大化", self.toggle_maximize,
                                           "最大化 / 还原窗口")
        self._foot_pet = self._top_btn(h, "回桌宠", self.hide_to_pet,
                                       "隐藏工作台，回到桌面角色（不退出程序）")
        self._theme_icon_name = "moon" if self._theme == "dark" else "sun"
        self._theme_btn.setIcon(icon(self._theme_icon_name, color, 15))
        self._icon_buttons[self._theme_btn] = (self._theme_icon_name, "muted")
        self._maximize_btn.setIcon(icon("maximize", color, 15))
        self._icon_buttons[self._maximize_btn] = ("maximize", "muted")
        self._foot_pet.setIcon(icon("arrow-left", color, 15))
        self._icon_buttons[self._foot_pet] = ("arrow-left", "muted")
        return bar

    @staticmethod
    def _sep() -> QFrame:
        """顶部工具条里的 1px 竖分隔线（分组用，不承载点击）。"""
        line = QFrame()
        line.setObjectName("vline")
        line.setFrameShape(QFrame.VLine)
        line.setFixedWidth(1)
        line.setFixedHeight(18)
        return line

    def _top_btn(self, row: QHBoxLayout, text: str, slot,
                 tip: str) -> QPushButton:
        btn = QPushButton("  " + text)
        btn.setObjectName("topButton")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(tip)
        btn.setIconSize(QSize(15, 15))
        btn.clicked.connect(slot)
        row.addWidget(btn)
        return btn

    # ---------------- 主区底部全局命令栏 ----------------
    def _build_command_bar(self) -> QWidget:
        """命令栏：附件区（文件/文件夹卡片）+ 选文件 / 选文件夹按钮 + 输入框 + 发送。

        选文件 / 选文件夹都先挂到上方附件卡片上，不自动发送；回车发送时再把
        附件路径拼进指令，仍走 模型 → path_guard → 授权卡，不绕过授权链。
        """
        bar = QWidget()
        bar.setObjectName("commandBar")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(theme.SP["xxl"], 0, theme.SP["xxl"],
                                 theme.SP["l"])
        outer.setSpacing(theme.SP["s"])

        # 附件展示区：有附件才显示，空时整条隐藏
        self._attachment_host = QWidget()
        self._attachment_host.setObjectName("attachmentHost")
        self._attachment_layout = QHBoxLayout(self._attachment_host)
        self._attachment_layout.setContentsMargins(0, 0, 0, 0)
        self._attachment_layout.setSpacing(theme.SP["s"])
        self._attachment_layout.addStretch(1)
        self._attachment_host.hide()
        outer.addWidget(self._attachment_host)

        composer = QWidget()
        composer.setObjectName("composer")
        composer.setProperty("focused", "false")
        # 整条命令栏都是拖放区：拖进来的文件直接变成附件（eventFilter 里处理）
        composer.setAcceptDrops(True)
        composer.installEventFilter(self)
        # 右键落在命令栏空白处（不是输入框）也给同一张菜单，不用去找输入框
        composer.setContextMenuPolicy(Qt.CustomContextMenu)
        composer.customContextMenuRequested.connect(
            lambda pos: self._composer_menu(composer, pos))
        self._composer = composer
        cv = QHBoxLayout(composer)
        cv.setContentsMargins(theme.SP["m"], theme.SP["xs"], theme.SP["xs"],
                              theme.SP["xs"])
        cv.setSpacing(theme.SP["xs"])

        # 「添加附件」：一个按钮加菜单，明写「选文件 / 选文件夹」。
        # 原来并排放两个只差一点点的图标，用户点了左边的还以为「只能开文件夹」。
        attach = QToolButton()
        attach.setObjectName("attachButton")
        attach.setIcon(icon("file", theme.T("TEXT2", self._theme), 16))
        attach.setIconSize(QSize(16, 16))
        attach.setFixedSize(30, 30)
        attach.setCursor(Qt.PointingHandCursor)
        attach.setToolTip("添加附件：选文件 / 选文件夹；"
                          "也可以把文件拖进来，或复制后按 Ctrl+V")
        attach.setPopupMode(QToolButton.InstantPopup)
        attach_menu = QMenu(attach)
        act_file = attach_menu.addAction("选择文件…")
        act_file.triggered.connect(self._pick_file)
        act_dir = attach_menu.addAction("选择文件夹…")
        act_dir.triggered.connect(self._pick_dir)
        attach.setMenu(attach_menu)
        self._icon_buttons[attach] = ("file", "muted")
        cv.addWidget(attach, 0, Qt.AlignVCenter)

        # 输入框：占位文案如实描述真实交互
        self._chat_input = QLineEdit()
        self._chat_input.setObjectName("commandInput")
        self._chat_input.setPlaceholderText(
            "写一句话，回车发送；附件按钮选文件或文件夹，文件 / 截图也能拖进来、Ctrl+V 粘贴")
        self._chat_input.returnPressed.connect(self._send)
        self._chat_input.setFixedHeight(theme.DIM["composer_h"])
        # 输入框拿到焦点时给整条命令栏描一圈强调色边（QSS 的 :focus-within 在 Qt 不生效）
        self._chat_input.installEventFilter(self)
        # 允许把文件拖进输入框；粘贴文件走 eventFilter 里的 Ctrl+V 分支
        self._chat_input.setAcceptDrops(True)
        # 右键菜单自己给：QLineEdit 默认那条「粘贴」只认纯文本，剪贴板里是
        # 文件或图片时按下去毫无反应——用户只能猜「是不是不支持」。
        self._chat_input.setContextMenuPolicy(Qt.CustomContextMenu)
        self._chat_input.customContextMenuRequested.connect(
            lambda pos: self._composer_menu(self._chat_input, pos))
        cv.addWidget(self._chat_input, 1)

        # 「模型切换」：聊天时随手换模型与推理等级，不必再开设置窗口
        self._model_switch = QToolButton()
        self._model_switch.setObjectName("modelSwitch")
        self._model_switch.setText(self._model_label(config.DEEPSEEK_MODEL))
        self._model_switch.setFocusPolicy(Qt.NoFocus)   # 不抢输入框的焦点
        self._model_switch.setToolTip(
            "选择对话模型与推理等级；选中后立即生效并写入本机配置")
        menu = QMenu(self._model_switch)
        # 每次展开时重建：勾选状态与当前推理等级都要跟真实值一致，
        # 只建一次的话切换完再打开菜单还是旧的勾
        menu.aboutToShow.connect(lambda: self._fill_model_menu(menu))
        # 先装一遍：菜单在构造时就该是可用的（不是空壳等第一次展开才长出来）
        self._fill_model_menu(menu)
        self._model_menu = menu
        self._model_switch.setMenu(menu)
        self._model_switch.setPopupMode(QToolButton.InstantPopup)
        cv.addWidget(self._model_switch, 0, Qt.AlignVCenter)

        # 「语音输入」：点一下开始录音，再点一下结束并转成文字填进输入框
        self._recorder = None
        self._voice_worker = None
        mic = QPushButton()
        mic.setObjectName("voiceMic")
        mic.setIcon(icon("mic", theme.T("TEXT2", self._theme), 16))
        mic.setIconSize(QSize(16, 16))
        mic.setFixedSize(30, 30)
        mic.setCursor(Qt.PointingHandCursor)
        mic.setToolTip("语音输入：点一下开始录音，再点一下结束并转成文字")
        mic.clicked.connect(self._toggle_voice)
        self._icon_buttons[mic] = ("mic", "muted")
        self._voice_btn = mic
        cv.addWidget(mic, 0, Qt.AlignVCenter)

        # 圆形发送按钮（右下角圆形向上箭头）
        send = QPushButton()
        send.setObjectName("sendRound")
        send.setIcon(icon("arrow-up", theme.T("ACCENT_TEXT", self._theme), 18))
        send.setIconSize(QSize(18, 18))
        send.setFixedSize(34, 34)
        send.setCursor(Qt.PointingHandCursor)
        send.setToolTip("发送（回车同效）")
        send.clicked.connect(self._send)
        self._icon_buttons[send] = ("arrow-up", "accent")
        self._send_btn = send                # 等回复时切成「停止」并换行为
        self._send_waiting = False
        cv.addWidget(send, 0, Qt.AlignVCenter)

        outer.addWidget(composer)
        return bar

    # 运行状态摘要的字段与顺序。底部不再常驻显示这些数字（见 _build_status），
    # 导航底部「本机数据」的悬浮提示按这份顺序拼出来，所以顺序与口径只有这一处。
    _SUMMARY_FIELDS = (("turns", "轮次"), ("events", "事件"), ("fail", "失败率"),
                       ("tokens", "token"), ("prefs", "偏好"), ("rules", "规则"),
                       ("chain", "哈希链"))

    def _build_status(self) -> QStatusBar:
        """底部只留操作反馈。

        这里原来常驻七个指标芯片（轮次 / 事件 / 失败率 / token / 偏好 / 规则 /
        哈希链）和一段模型状态，窗口最下面一条永远是数字加模型名，看久了只剩
        噪音；这些数字在「执行轨迹」页与「关于与设置」页都有出处，按需看更
        合适。整份摘要挂在导航「本机数据」的悬浮提示上。
        """
        self._status = QStatusBar(self)
        self._status.setObjectName("statusBar")
        self._status.setSizeGripEnabled(False)

        self._feedback = QLabel("")
        self._feedback.setObjectName("feedbackLabel")
        self._status.addPermanentWidget(self._feedback)
        self._feedback_timer = QTimer(self)
        self._feedback_timer.setSingleShot(True)
        self._feedback_timer.timeout.connect(self._feedback.clear)
        self._status_full = "就绪"
        return self._status

    def _ghost(self, text, slot, icon_name=None) -> QPushButton:
        btn = QPushButton("  " + text if icon_name else text)
        btn.setObjectName("ghostButton")
        if icon_name:
            text_color, _ = _icon_palette(self._theme)
            btn.setIcon(icon(icon_name, text_color, 15))
            btn.setIconSize(QSize(15, 15))
            self._icon_buttons[btn] = (icon_name, "normal")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _button_row(self, *buttons) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, theme.SP["s"], 0, 0)
        h.setSpacing(theme.SP["s"])
        for b in buttons:
            h.addWidget(b)
        h.addStretch(1)
        return row

    def _card(self, title: str, desc: str = "") -> tuple:
        """一块设置/信息卡片：返回 (卡片控件, 往里追加内容的竖向布局)。"""
        card = QWidget()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        v.setContentsMargins(theme.SP["l"], theme.SP["m"], theme.SP["l"],
                             theme.SP["m"])
        v.setSpacing(theme.SP["xs"])
        t = QLabel(title)
        t.setObjectName("cardTitle")
        v.addWidget(t)
        if desc:
            d = QLabel(desc)
            d.setObjectName("cardDesc")
            d.setWordWrap(True)
            v.addWidget(d)
        return card, v

    def _page_shell(self, hint: str):
        """页面说明统一显示在顶栏副标题，页面里只放数据和操作。

        hint 仍由 PAGE_DEFS 传入，但不再在页内重复渲染一行同样的文字。
        """
        page = QWidget()
        page.setObjectName("pageCard")
        v = QVBoxLayout(page)
        v.setContentsMargins(theme.SP["xl"], theme.SP["l"], theme.SP["xl"],
                             theme.SP["l"])
        v.setSpacing(theme.SP["m"])
        return page, v

    @staticmethod
    def _fit_wrapped(label, width: int = 460):
        """给自动换行的说明标签钉死宽度与最小高度。

        Qt 在「带对齐标志的布局项里放 wordWrap QLabel」时只按 sizeHint 估高，
        行数一多就少算，最后一行会被拦腰裁掉（实测「授权卡；你点过…」整段消失）。
        这里按真实字体量一次 heightForWidth，再写成最小高度。
        """
        label.setWordWrap(True)
        label.setFixedWidth(width)
        label.ensurePolished()
        label.setMinimumHeight(max(18, int(label.heightForWidth(width))))
        return label

    def _empty_panel(self, icon_name: str, title: str, desc: str) -> QWidget:
        """页面级空状态：一枚描边图标 + 一句标题 + 一句说明，垂直居中。"""
        wrap = QWidget()
        wrap.setObjectName("emptyState")
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, theme.SP["xl"], 0, theme.SP["xl"])
        v.setSpacing(theme.SP["s"])
        v.addStretch(1)

        mark = QLabel()
        mark.setObjectName("emptyStateMark")
        mark.setFixedSize(44, 44)
        mark.setAlignment(Qt.AlignCenter)
        mark.setPixmap(icon(icon_name, theme.T("TEXT3", self._theme), 20)
                       .pixmap(20, 20))
        v.addWidget(mark, 0, Qt.AlignHCenter)

        head = QLabel(title)
        head.setObjectName("emptyStateTitle")
        head.setAlignment(Qt.AlignCenter)
        v.addWidget(head, 0, Qt.AlignHCenter)

        body = self._fit_wrapped(QLabel(desc), 460)
        body.setObjectName("emptyStateDesc")
        body.setAlignment(Qt.AlignCenter)
        v.addWidget(body, 0, Qt.AlignHCenter)
        v.addStretch(1)
        return wrap

    def _table_zone(self, widget, icon_name: str, title: str, desc: str):
        """「有数据看表格 / 没数据看空状态」二选一，不留一张空网格。

        返回一个 QStackedWidget，refresh 时用 ``_sync_empty`` 切页即可。
        """
        stack = QStackedWidget()
        stack.setObjectName("tableZone")
        stack.addWidget(widget)
        stack.addWidget(self._empty_panel(icon_name, title, desc))
        if not hasattr(self, "_empty_zones"):
            self._empty_zones = {}
        self._empty_zones[id(widget)] = stack
        return stack

    def _sync_empty(self, widget, count: int):
        """按条数切换表格 / 空状态，并顺手藏掉对空数据无意义的操作按钮。"""
        stack = getattr(self, "_empty_zones", {}).get(id(widget))
        if stack is not None:
            stack.setCurrentIndex(0 if count else 1)

    @staticmethod
    def _table(headers) -> QTableWidget:
        t = QTableWidget(0, len(headers))
        t.setObjectName("dataTable")
        t.setHorizontalHeaderLabels(headers)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setAlternatingRowColors(True)
        # 只靠 QSS 画的横向发丝分格：原生网格线会和圆角打架，也过重
        t.setShowGrid(False)
        t.setFrameShape(QFrame.NoFrame)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(theme.DIM["table_row_h"])
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.horizontalHeader().setHighlightSections(False)
        t.horizontalHeader().setFixedHeight(32)
        return t

    # ---------------- 附件：分类图标 / 卡片 / 增删 ----------------
    def _attachment_icon(self, path: str) -> str:
        """根据路径类型返回矢量线框图标名（ui/icons.py），不再用彩色 emoji。"""
        if os.path.isdir(path):
            return "folder"
        ext = Path(path).suffix.lower()
        if ext in self.ATT_IMAGE:
            return "image"
        if ext in self.ATT_DOC:
            return "file-text"
        if ext in self.ATT_CODE:
            return "code"
        if ext in self.ATT_ARCHIVE:
            return "archive"
        if ext in self.ATT_AUDIO:
            return "music"
        if ext in self.ATT_VIDEO:
            return "video"
        return "file"

    def _add_attachment(self, path: str, quiet: bool = False):
        """把一个文件 / 文件夹加入附件列表，并在上方生成可删除的卡片。

        quiet=True 用于批量加入：提示由调用方汇总成一条，避免多选时
        连刷好几条「已添加附件」。
        """
        if not path:
            return
        path = str(path)      # 调用方偶尔传 Path：下游一律按字符串比较与读取
        if path in self._attached_files:
            self._notify("该文件 / 文件夹已在附件列表中", ok=False)
            return
        self._attached_files.append(path)

        card = QWidget()
        card.setObjectName("attachmentCard")
        h = QHBoxLayout(card)
        h.setContentsMargins(8, 4, 4, 4)
        h.setSpacing(6)

        name = os.path.basename(path) or path
        # 图片附件直接给缩略图：粘贴进来的图叫 paste-20261217-110636.png，
        # 光看文件名认不出是哪张，缩略图比图标有用。超大图不解码：几千万像素
        # 的原图在界面线程里铺一遍，够卡住半秒，不如退回普通图标。
        thumb = None
        if Path(path).suffix.lower() in self.ATT_IMAGE:
            try:
                if os.path.getsize(path) <= self.THUMB_MAX_BYTES:
                    thumb = QPixmap(path)
            except OSError:
                thumb = None
        if thumb is not None and not thumb.isNull():
            icon_lab = QLabel()
            icon_lab.setPixmap(thumb.scaled(QSize(30, 22), Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation))
            icon_lab.setFixedSize(30, 22)
            icon_lab.setAlignment(Qt.AlignCenter)
        else:
            icon_lab = icon_label(self._attachment_icon(path), "#cbd5e1", 16)
        icon_lab.setToolTip(path)
        lab = QLabel(name)
        lab.setToolTip(path)
        h.addWidget(icon_lab)
        h.addWidget(lab)

        btn = QPushButton("✕")
        btn.setFixedSize(16, 16)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._remove_attachment(path, card))
        h.addWidget(btn)

        # 插到末尾弹簧之前
        self._attachment_layout.insertWidget(
            self._attachment_layout.count() - 1, card)
        self._attachment_host.show()
        self._chat_input.setFocus()
        if not quiet:
            self._notify("已添加附件，可以输入指令后回车发送")

    @staticmethod
    def _local_paths_from_mime(mime) -> list:
        """从剪贴板 / 拖放数据里取出真实存在的本机文件与文件夹路径。

        浏览器复制图片、网页复制链接给的都是非本地 URL（toLocalFile 为空），
        这些不是「用户想交给凌零的文件」，直接跳过；返回空列表调用方就
        放行默认行为（插入文本），不会把一次普通粘贴吃掉。
        """
        if mime is None or not mime.hasUrls():
            return []
        paths = []
        for url in mime.urls():
            path = url.toLocalFile()
            if path and os.path.exists(path) and path not in paths:
                paths.append(path)
        return paths

    def _attach_paths(self, paths) -> int:
        """批量加入附件，返回真正新增的个数；提示只汇总成一条。"""
        added = 0
        for path in paths or []:
            if path in self._attached_files:
                continue
            self._add_attachment(path, quiet=True)
            added += 1
        if added:
            self._notify("已添加 %d 个附件，可以输入指令后回车发送" % added)
        return added

    def _paste_clipboard(self) -> bool:
        """剪贴板里有文件或图片就挂成附件，返回是否吃掉了这次粘贴。

        资源管理器复制的文件走 url；截图工具、浏览器「复制图片」给的是
        一张位图，没有本地路径，先落成 png 再当附件。纯文字返回 False，
        调用方放行默认粘贴。
        """
        clip = QApplication.clipboard()
        paths = self._local_paths_from_mime(clip.mimeData())
        if paths:
            self._attach_paths(paths)
            return True
        from . import file_picker
        image_path = file_picker.clipboard_image_path()
        if image_path:
            self._attach_paths([image_path])
            return True
        return False

    def _paste_here(self):
        """右键菜单里的「粘贴」：文件 / 图片进附件区，纯文本插到光标处。"""
        if self._paste_clipboard():
            return
        text = QApplication.clipboard().text()
        if text:
            self._chat_input.insert(text)
        self._chat_input.setFocus()

    def _composer_menu(self, source, pos):
        """命令栏右键菜单：粘贴走附件逻辑，编辑项与「选文件」随手可点。

        Qt 给 QLineEdit 的默认菜单只有剪切/复制/粘贴/全选，那个「粘贴」在
        剪贴板是文件时什么都不会发生；这里换成真正有反应的那一套。
        """
        clip = QApplication.clipboard().mimeData()
        has_files = bool(self._local_paths_from_mime(clip))
        has_image = bool(clip is not None and not clip.hasUrls()
                         and clip.hasImage())
        has_text = bool(clip is not None and clip.hasText())
        selected = self._chat_input.hasSelectedText()

        menu = QMenu(self)
        act_paste = menu.addAction(
            "粘贴为附件" if (has_files or has_image) else "粘贴")
        act_paste.setEnabled(has_files or has_image or has_text)
        act_paste.triggered.connect(self._paste_here)
        menu.addSeparator()
        act_cut = menu.addAction("剪切")
        act_cut.setEnabled(selected)
        act_cut.triggered.connect(self._chat_input.cut)
        act_copy = menu.addAction("复制")
        act_copy.setEnabled(selected)
        act_copy.triggered.connect(self._chat_input.copy)
        act_clear = menu.addAction("清空输入框")
        act_clear.setEnabled(bool(self._chat_input.text()))
        act_clear.triggered.connect(self._chat_input.clear)
        menu.addSeparator()
        menu.addAction("选择文件…").triggered.connect(self._pick_file)
        menu.addAction("选择文件夹…").triggered.connect(self._pick_dir)
        menu.exec_(source.mapToGlobal(pos))
        menu.deleteLater()

    def _set_drop_hint(self, active: bool):
        """拖放悬停时把命令栏描成强调色虚线，告诉用户「松手就加入附件」。"""
        if getattr(self, "_composer", None) is None:
            return
        self._composer.setProperty("dropping", "true" if active else "false")
        _repolish(self._composer)

    def _remove_attachment(self, path: str, widget: QWidget):
        if path in self._attached_files:
            self._attached_files.remove(path)
        widget.hide()
        widget.setParent(None)
        widget.deleteLater()
        if not self._attached_files:
            self._attachment_host.hide()

    def _clear_attachments(self):
        """发送后清空附件列表与卡片 UI。"""
        for i in reversed(range(self._attachment_layout.count())):
            widget = self._attachment_layout.itemAt(i).widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._attached_files.clear()
        self._attachment_host.hide()

    # ---------------- 页面：对话（右侧可展开内置网页） ----------------
    def _build_chat_page(self, hint):
        page, v = self._page_shell(hint)

        # 对话与内置网页并排放在同一页：同一份会话、同一套授权，本来就是
        # 一个功能的两面，做成两个页签只会让人来回点。网页默认收起，输入栏
        # 左侧的「网页」按钮展开/收起，需要时才占宽度，不用时不占地方。
        self._chat_split = QSplitter(Qt.Horizontal)
        self._chat_split.setObjectName("chatSplit")
        self._chat_split.setChildrenCollapsible(False)
        self._chat_split.setHandleWidth(1)

        convo = QWidget()
        cv = QVBoxLayout(convo)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)

        # 用 QScrollArea + 自绘 QLabel 气泡，才能真正做出圆角
        # （QTextBrowser 富文本不支持 border-radius / display:inline-block）。
        self._chat_scroll = QScrollArea()
        self._chat_scroll.setObjectName("chatScroll")
        self._chat_scroll.setWidgetResizable(True)
        self._chat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._chat_list = QWidget()
        self._chat_list.setObjectName("chatList")
        self._chat_layout = QVBoxLayout(self._chat_list)
        s = theme.SP["s"]
        self._chat_layout.setContentsMargins(s, s, s, s)
        self._chat_layout.setSpacing(theme.SP["m"])
        self._chat_layout.addStretch(1)
        self._chat_scroll.setWidget(self._chat_list)
        self._bubble_rows = []
        cv.addWidget(self._chat_scroll, 1)
        self._chat_split.addWidget(convo)

        # 内置网页是这一页的一部分，默认不显示
        self._web_open = False
        self._web_panel = self._build_web_panel()
        self._web_panel.hide()
        self._chat_split.addWidget(self._web_panel)
        self._chat_split.setStretchFactor(0, 3)
        self._chat_split.setStretchFactor(1, 2)
        self._chat_split.setSizes([680, 420])

        v.addWidget(self._build_cap_bar())
        v.addWidget(self._build_conv_bar())
        v.addWidget(self._chat_split, 1)
        return page, self._refresh_chat

    # ---------------- 多会话：对话 1 / 2 / 3 ----------------
    def _build_conv_bar(self):
        """对话页顶部的会话条：新建 / 切换 / 删除当前对话。

        以前只有一条对话记录，想换个话题只能「新建对话」把旧的清掉，
        回看就没了。现在每条对话各存一份，点标签来回切，删除只删当前这条。
        """
        bar = QWidget()
        bar.setObjectName("convBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, theme.SP["s"])
        h.setSpacing(theme.SP["s"])

        self._conv_strip = QWidget()
        self._conv_strip.setObjectName("convStrip")
        self._conv_strip_layout = QHBoxLayout(self._conv_strip)
        self._conv_strip_layout.setContentsMargins(0, 0, 0, 0)
        self._conv_strip_layout.setSpacing(6)

        scroll = QScrollArea()
        scroll.setObjectName("convScroll")
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(34)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(self._conv_strip)
        h.addWidget(scroll, 1)

        self._conv_new_btn = QPushButton("新建对话")
        self._conv_new_btn.setObjectName("capChip")
        self._conv_new_btn.setCursor(Qt.PointingHandCursor)
        self._conv_new_btn.setToolTip("开一条新对话；当前这条原样保留，随时切回来")
        self._conv_new_btn.clicked.connect(self._new_conversation)
        h.addWidget(self._conv_new_btn)

        self._conv_del_btn = QPushButton("删除当前")
        self._conv_del_btn.setObjectName("capChip")
        self._conv_del_btn.setCursor(Qt.PointingHandCursor)
        self._conv_del_btn.setToolTip("只删当前这条对话记录，长期记忆与偏好保留")
        self._conv_del_btn.clicked.connect(self._delete_conversation)
        h.addWidget(self._conv_del_btn)

        self._refresh_conv_bar()
        return bar

    def _refresh_conv_bar(self):
        """按会话列表重建标签：当前那条高亮，标题挂在悬停提示里。"""
        layout = getattr(self, "_conv_strip_layout", None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        sessions = self.fw.memory.sessions()
        for index, session in enumerate(sessions):
            btn = QPushButton("对话 %d" % (index + 1))
            btn.setObjectName("capChip")
            btn.setCheckable(True)
            btn.setChecked(bool(session["current"]))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip("%s\n%d 条消息" % (session["title"], session["count"]))
            btn.clicked.connect(
                lambda _checked=False, sid=session["id"]:
                self._switch_conversation(sid))
            layout.addWidget(btn)
        layout.addStretch(1)

    def _switch_conversation(self, sid: str):
        if getattr(self.fw, "_busy", False):
            self._notify("这一轮还没结束，等它说完再切对话", ok=False)
            self._refresh_conv_bar()
            return
        if not self.fw.memory.switch_session(sid):
            self._notify("找不到这条对话，可能已经被删除", ok=False)
            return
        self._rendered_session = None     # 强制整屏重建
        self._refresh_chat()
        self._notify("已切换对话")

    def _confirm_delete_conversation(self, current, index: int) -> bool:
        """删除前的确认：单独成方法，离屏测试可以替换掉不弹框。"""
        title = "对话 %d · %s" % (index + 1, current["title"])
        note = "%d 条消息 · 删除后无法恢复" % current["count"]
        return _ConfirmDialog.ask(
            self, "删除当前对话",
            "这条对话的记录会被删掉；其它对话、长期记忆与偏好都不受影响。",
            item_title=title, item_note=note,
            ok_text="删除这条对话")

    def _delete_conversation(self):
        if getattr(self.fw, "_busy", False):
            self._notify("这一轮还没结束，等它说完再删除对话", ok=False)
            return
        sessions = self.fw.memory.sessions()
        current = next((s for s in sessions if s["current"]), None)
        if current is None:
            self._notify("找不到当前对话", ok=False)
            return
        if not current["count"] and len(sessions) <= 1:
            self._notify("当前对话是空的，没有要删的内容")
            return
        index = sessions.index(current)
        if not self._confirm_delete_conversation(current, index):
            self._notify("已取消删除")
            return
        self.fw.memory.delete_session(self.fw.memory.current_session_id())
        self._rendered_session = None
        self._refresh_chat()
        self._notify("已删除当前对话")

    # ---------------- 对话页能力条：多智能体 / 知识库 ----------------
    def _build_cap_bar(self):
        """对话页顶部的能力条：多智能体与知识库都在这一个界面里开关。

        这两个能力以前只在网页端暴露，桌面这侧要靠内嵌网页才能碰到，
        等于把「同一个会话的两个能力」藏进另一套界面。现在它们是对话页
        的一部分：开关状态、知识库块数、入库入口都在这里。
        """
        bar = QWidget()
        bar.setObjectName("capBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, theme.SP["s"])
        h.setSpacing(theme.SP["s"])

        self._cap_agent = QPushButton("多智能体")
        self._cap_agent.setObjectName("capChip")
        self._cap_agent.setCheckable(True)
        self._cap_agent.setChecked(bool(config.MULTI_AGENT_ENABLED))
        self._cap_agent.setCursor(Qt.PointingHandCursor)
        self._cap_agent.setToolTip(
            "开启后：先由规划者把任务拆成 3~6 步，执行者逐步做，"
            "审查者不满意就打回重做，最后把每步结果回填到对话里")
        self._cap_agent.toggled.connect(self._on_multi_agent_toggled)
        h.addWidget(self._cap_agent)

        self._cap_kb = QPushButton("知识库")
        self._cap_kb.setObjectName("capChip")
        self._cap_kb.setCheckable(True)
        self._cap_kb.setChecked(bool(config.KB_ENABLED))
        self._cap_kb.setCursor(Qt.PointingHandCursor)
        self._cap_kb.setToolTip(
            "开启后：每次提问先检索已入库的资料，命中就作为参考资料一起发给模型。"
            "内置本地索引，装好就能用，不需要下载模型")
        self._cap_kb.toggled.connect(self._on_kb_toggled)
        h.addWidget(self._cap_kb)

        self._kb_btn = QToolButton()
        self._kb_btn.setObjectName("kbManage")
        self._kb_btn.setText("管理")
        self._kb_btn.setCursor(Qt.PointingHandCursor)
        self._kb_btn.setToolTip("往知识库里加文件、看块数、清空")
        self._kb_btn.setPopupMode(QToolButton.InstantPopup)
        self._kb_btn.setMenu(self._build_kb_menu())
        h.addWidget(self._kb_btn)

        self._kb_count = QLabel("")
        self._kb_count.setObjectName("capNote")
        h.addWidget(self._kb_count)
        h.addStretch(1)

        # 不在这里查块数：rag_client 第一次调用会拉起子进程，开窗时去等它
        # 就是拿一个可能几秒的冷启动换一行小字。开启知识库时再查。
        return bar

    def _build_kb_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction("添加文件入库…", self._kb_add_files)
        menu.addAction("清空知识库", self._kb_reset)
        return menu

    def _run_kb_job(self, op: str, on_done, **kwargs) -> bool:
        """交给后台线程跑一次知识库操作，完成后回主线程调 on_done。

        同一时间只放一个任务：嵌入模型加载本身就要一份资源，排队比并发
        更可预期；用户连点两下时第二下直接提示「正在处理」，不叠进程。
        """
        if self._kb_job_cb is not None:
            self._notify("知识库正在处理上一个任务，稍等一下", ok=False)
            return False
        self._kb_job_cb = on_done
        bridge = self._kb_bridge

        def _work():
            res, err = _kb_do(op, **kwargs)
            try:
                bridge.job_done.emit(op, res, err)
            except RuntimeError:
                pass    # 窗口已销毁：结果没人要了，安静收工

        threading.Thread(target=_work, daemon=True, name="kb-%s" % op).start()
        return True

    def _on_kb_job_done(self, _op: str, res, err: str):
        cb, self._kb_job_cb = self._kb_job_cb, None
        if cb is None:
            return
        try:
            cb(res or {}, err or "")
        except Exception as e:      # noqa: BLE001 单次刷新失败不拖垮窗口
            logger.warning(f"[Workspace] 知识库回调失败: {e}")

    def _refresh_kb_count(self):
        """把知识库块数显示在能力条上；依赖缺失时说清缺什么，不假装有数据。"""
        label = getattr(self, "_kb_count", None)
        if label is None:
            return
        if self._kb_job_cb is not None:
            return      # 已经有任务在跑，结果回来时会一起刷新
        label.setText("正在检查知识库…")

        def _done(res, err):
            n = int(res.get("count", -1)) if not err else -1
            if n < 0:
                label.setText("知识库不可用：%s"
                              % (err or "缺少依赖或子进程未就绪")[:60])
            else:
                label.setText("已入库 %d 块" % n)

        self._run_kb_job("count", _done)

    def _on_multi_agent_toggled(self, on: bool):
        config.MULTI_AGENT_ENABLED = bool(on)
        config.save_user_settings(multi_agent=bool(on))
        self._notify("已开启多智能体：下一条指令走「规划 → 执行 → 审查」"
                     if on else "已关闭多智能体：回到单模型直答")

    def _on_kb_toggled(self, on: bool):
        config.KB_ENABLED = bool(on)
        config.save_user_settings(kb_enabled=bool(on))
        self._refresh_kb_count()
        self._notify("已开启知识库：提问前会先检索已入库资料"
                     if on else "已关闭知识库：恢复只按对话回答")

    def _kb_add_files(self):
        from . import file_picker

        picked = file_picker.pick_files(self)
        if not picked:
            return
        self._notify("正在入库 %d 个文件…" % len(picked))

        def _done(res, err):
            if err:
                self._notify("入库失败：%s" % err, ok=False)
                return
            added = int(res.get("added") or 0)
            failed = list(res.get("failed") or [])
            self._refresh_kb_count()
            if failed:
                self._notify("入库 %d 块，%d 个文件失败：%s"
                             % (added, len(failed), "；".join(failed[:2])),
                             ok=False)
            else:
                self._notify("已入库 %d 块，可以打开「知识库」开关提问了" % added)

        self._run_kb_job("add_files", _done, paths=picked)

    def _kb_reset(self):
        if not self._confirm(
                "清空知识库", "清空已入库的全部资料？",
                "只清知识库里的分块，不动你的原文件。"):
            return

        def _done(_res, err):
            if err:
                self._notify("清空失败：%s" % err, ok=False)
                return
            self._refresh_kb_count()
            self._notify("知识库已清空")

        self._notify("正在清空知识库…")
        self._run_kb_job("reset", _done)

    def _toggle_web_panel(self, on=None):
        """展开/收起对话页右侧的内置网页。

        它不再是「另一个页面」，只是这一页右边的一块：展开时对话与网页同时
        可见，可以一边看网页一边在命令栏里下指令。
        """
        want = (not self._web_open) if on is None else bool(on)
        self._web_open = want
        self._web_panel.setVisible(want)
        btn = getattr(self, "_web_toggle", None)
        if btn is not None and btn.isChecked() != want:
            btn.setChecked(want)
        if want:
            self._refresh_web()

    # 空对话页的引导语：都是这个产品真能做到的事，点一下只是把句子填进输入框，
    # 仍然由用户自己按回车决定要不要发。
    CHAT_SUGGESTIONS = (
        "介绍一下你能做什么",
        "帮我写一份周报文档",
        "我让你记过哪些偏好？",
    )

    def _build_chat_empty(self) -> QWidget:
        """空对话页：图标 + 一句标题 + 一句说明 + 一排可点的引导语。"""
        wrap = QWidget()
        wrap.setObjectName("emptyState")
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, theme.SP["xxl"], 0, theme.SP["xxl"])
        v.setSpacing(theme.SP["s"])
        v.addStretch(1)

        mark = QLabel()
        mark.setObjectName("emptyStateMark")
        mark.setFixedSize(44, 44)
        mark.setAlignment(Qt.AlignCenter)
        mark.setPixmap(icon("sparkle", theme.T("TEXT3", self._theme), 20)
                       .pixmap(20, 20))
        v.addWidget(mark, 0, Qt.AlignHCenter)

        title = QLabel("还没有对话")
        title.setObjectName("emptyStateTitle")
        title.setAlignment(Qt.AlignCenter)
        v.addWidget(title, 0, Qt.AlignHCenter)

        desc = QLabel("在底部命令栏写一句话，或点一下桌宠直接说。")
        desc.setObjectName("emptyStateDesc")
        desc.setAlignment(Qt.AlignCenter)
        self._fit_wrapped(desc, 380)
        v.addWidget(desc, 0, Qt.AlignHCenter)

        chips = QHBoxLayout()
        chips.setSpacing(theme.SP["s"])
        chips.addStretch(1)
        for text in self.CHAT_SUGGESTIONS:
            chip = QPushButton(text)
            chip.setObjectName("suggestChip")
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _checked=False, t=text: self._fill_command(t))
            chips.addWidget(chip)
        chips.addStretch(1)
        v.addSpacing(theme.SP["xs"])
        v.addLayout(chips)
        v.addStretch(1)
        return wrap

    def _fill_command(self, text: str):
        """把引导语填进命令栏并聚焦，发不发由用户决定。"""
        self._chat_input.setText(text)
        self._chat_input.setFocus()
        self._chat_input.setCursorPosition(len(text))

    def _sync_send_button(self):
        """发送键跟着「正在等回复」切换：等的时候是停止方块，空闲时是发送箭头。

        以前只有一个箭头，加载期间还能反复点，用户不知道点了会不会再发一次。
        现在加载中点它就是「停下当前任务」。
        """
        btn = getattr(self, "_send_btn", None)
        if btn is None:
            return
        waiting = bool(getattr(self, "_awaiting_reply", False))
        # 每次都按当前状态重设，不靠缓存短路：中途任何异常路径都会让缓存与
        # 真实状态错位，之后就再也不切换了（表现为「一直在转、图标不变」）。
        self._send_waiting = waiting
        name = "stop" if waiting else "arrow-up"
        btn.setIcon(icon(name, theme.T("ACCENT_TEXT", self._theme), 18))
        btn.setToolTip("停止当前任务" if waiting else "发送（回车同效）")
        if hasattr(self, "_icon_buttons"):
            self._icon_buttons[btn] = (name, "accent")

    def _stop_current(self):
        """点停止：中断在途任务并复位界面（已经做完的保留）。"""
        try:
            self.fw.cancel_current()
        except Exception:                  # noqa: BLE001 停止失败也不能卡住界面
            pass
        self._awaiting_reply = False
        self._feedback_timer.stop()
        self._feedback.setText("已停止")
        self._feedback.setProperty("role", "good")
        _repolish(self._feedback)
        self._feedback_timer.start(4000)
        self._hide_thinking()              # 「正在思考」卡片立刻撤掉，别停在半空
        self._sync_send_button()

    def _send(self):
        # 正在等回复：这个位置现在是「停止」，点了就中断，不会重复发送
        if bool(getattr(self, "_awaiting_reply", False)):
            self._stop_current()
            return
        # 设置窗口里改过模型的话，发下一条之前把下拉框对齐到真实生效值
        self._sync_model_combo()
        text = self._chat_input.text().strip()

        # 没文字也没附件，不发送
        if not text and not self._attached_files:
            self._notify("先在底部写一句话或添加附件再发送", ok=False)
            return

        # 拼接附件路径指令；只传附件没写字时给一句默认指令
        if self._attached_files:
            from . import file_picker
            if not text:
                # 全是图就说「看图」，别让视觉模型收到「阅读并分析以下文件」
                only_images = all(
                    Path(p).suffix.lower() in self.ATT_IMAGE
                    for p in self._attached_files)
                text = ("看看这张图，告诉我里面有什么"
                        if only_images else "请帮我阅读并分析以下文件")
            commands = [file_picker.compose_command(p)
                        for p in self._attached_files]
            text = text + "\n" + "\n".join(commands)
            self._clear_attachments()

        self._chat_input.clear()
        self._turn_steps = []

        # 多智能体：走「规划 → 执行 → 审查」，每步结果回填到对话流
        if bool(getattr(config, "MULTI_AGENT_ENABLED", False)):
            self._run_multi_agent(text)
            return

        # 知识库：先检索，命中就把资料拼在问题前面一起发。检索走后台：
        # 子进程与主进程的原生库隔离，调用不能放在界面线程里做。
        if bool(getattr(config, "KB_ENABLED", False)):
            self._start_kb_search(text)
            return

        self.fw.send_command(text)
        self.switch_page(page_index("chat"))
        self._refresh_chat()
        self._await_reply()

    def _start_kb_search(self, text: str, wait_left: int = 15):
        """检索期间先挂上「正在检索知识库」，检索回来再真正发指令。

        刚打开「知识库」开关时可能还在查块数：这时不把这句话按「没开
        知识库」静默发出去，而是等前一个任务收尾再检索（约 3 秒上限）。
        """
        if self._kb_job_cb is not None:
            if wait_left <= 0:
                self._notify("知识库准备超时，按原问题发送", ok=False)
                self.fw.send_command(text)
                self._refresh_chat()
                self._await_reply()
                return
            self.switch_page(page_index("chat"))
            self._awaiting_reply = True
            self._feedback_timer.stop()
            self._feedback.setText("知识库正在准备，稍等一下…")
            self._feedback.setProperty("role", "good")
            _repolish(self._feedback)
            self._show_thinking()
            QTimer.singleShot(
                200, lambda: self._start_kb_search(text, wait_left - 1))
            return

        self._kb_pending_text = text
        self.switch_page(page_index("chat"))
        self._refresh_chat()
        self._awaiting_reply = True
        self._feedback_timer.stop()
        self._feedback.setText("正在检索知识库…")
        self._feedback.setProperty("role", "good")
        _repolish(self._feedback)
        self._show_thinking()

        def _done(res, err):
            pending = getattr(self, "_kb_pending_text", "") or ""
            self._kb_pending_text = ""
            self._awaiting_reply = False
            self._sync_send_button()
            self._hide_thinking()
            if err:
                self._notify("知识库暂不可用：%s（按原问题发送）" % err, ok=False)
            else:
                ctx = str(res.get("ctx") or "")
                if ctx:
                    pending = "【参考资料·知识库】\n%s\n\n%s" % (ctx, pending)
                else:
                    self._notify("知识库没有命中，按原问题发送")
            self.fw.send_command(pending)
            self._refresh_chat()
            self._await_reply()

        if not self._run_kb_job("search", _done, text=text):
            # 上一个任务还没完：别让这句话石沉大海，直接按原问题发
            self._kb_pending_text = ""
            self.fw.send_command(text)
            self._refresh_chat()
            self._await_reply()

    def _run_multi_agent(self, text: str):
        """把任务交给多智能体，后台跑，完成后按步骤回填对话流。"""
        self.switch_page(0)
        self._add_bubble("user", text, time.time())
        self._add_bubble(
            "ai", "多智能体已接单：先拆步骤，再逐步执行与审查，完成后在这里汇总。",
            time.time())
        self._ma_worker = _MultiAgentWorker(text, self)
        self._ma_worker.done.connect(self._on_agent_done)
        self._ma_worker.failed.connect(self._on_agent_failed)
        self._ma_worker.start()

    def _on_agent_done(self, payload: dict):
        results = list(payload.get("results") or [])
        lines = []
        for i, r in enumerate(results, start=1):
            review = r.get("review") or {}
            mark = "✓" if review.get("passed", True) else "×"
            lines.append("%d. %s  %s" % (i, r.get("step", ""), mark))
        head = "多智能体完成 · %d 步 · 模型调用 %s 次 · 用时 %ss" % (
            len(payload.get("steps") or []), payload.get("calls", "?"),
            payload.get("elapsed", "?"))
        final = ""
        if results:
            final = str(results[-1].get("result") or "").strip()
        body = head + ("\n" + "\n".join(lines) if lines else "")
        if final:
            body += "\n\n结论：\n" + final
        self._add_bubble("ai", body, time.time())
        self._refresh_chat()

    def _on_agent_failed(self, message: str):
        self._add_bubble("ai", "多智能体执行失败：%s" % message, time.time())
        self._notify("多智能体执行失败", ok=False)
        self._refresh_chat()

    # ---------------- 模型切换 ----------------
    # 官方模型：名称 + 一句实话（别写成「更强」这种没法验证的话）
    MODEL_PRESETS = (
        ("deepseek-chat", "通用对话 · 响应快"),
        ("deepseek-reasoner", "深度推理 · 更慢更准"),
    )

    @staticmethod
    def _model_label(name: str) -> str:
        """聊天栏只占一小块：去掉 deepseek- 前缀，过长的模型名截断。"""
        short = (name or "").strip()
        if short.startswith("deepseek-"):
            short = short[len("deepseek-"):]
        if len(short) > 16:
            short = short[:15] + "…"
        return f"{short or '模型'} ▾"

    def _fill_model_menu(self, menu: QMenu):
        """重建模型菜单：当前模型与推理等级打勾，另给一个自定义入口。

        模型名必须允许自定义：不少聚合网关把 DeepSeek 标成 Flash / Pro / V3
        这类名字，官方清单不可能穷举；写死一份列表等于逼用户去改配置文件。
        """
        menu.clear()
        models = QActionGroup(menu)
        models.setExclusive(True)
        cur = config.DEEPSEEK_MODEL
        # 当前接入档的候选模型 + 官方 DeepSeek 两项（很多网关就是转发它）。
        # 只列 DeepSeek 的话，换成 Kimi / 通义后这里看不到自己在用哪个模型。
        presets = list(self.MODEL_PRESETS)
        known = [name for name, _d in presets]
        for name in config.profile(config.ACTIVE_PROVIDER)["models"]:
            if name not in known:
                presets.append((name, "当前接入"))
        known = [name for name, _d in presets]
        for name, desc in presets:
            act = menu.addAction(("%s    %s" % (name, desc)).strip())
            act.setCheckable(True)
            act.setChecked(name == cur)
            models.addAction(act)
            act.triggered.connect(
                lambda _checked=False, model=name: self._on_model_changed(model))
        if cur and cur not in known:
            # 自填的模型名也要出现，否则菜单里看不到当前到底在用哪一个
            act = menu.addAction("%s    （自定义）" % cur)
            act.setCheckable(True)
            act.setChecked(True)
            models.addAction(act)
            act.triggered.connect(
                lambda _checked=False, model=cur: self._on_model_changed(model))

        menu.addSeparator()
        sub = menu.addMenu("推理等级")
        efforts = QActionGroup(sub)
        efforts.setExclusive(True)
        for key, label in config.REASONING_EFFORTS:
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(config.REASONING_EFFORT == key)
            efforts.addAction(act)
            act.triggered.connect(
                lambda _checked=False, k=key: self._on_reasoning_changed(k))

        menu.addSeparator()
        custom = menu.addAction("自定义模型名…")
        custom.triggered.connect(self._ask_custom_model)

    def _on_reasoning_changed(self, key):
        """推理等级：低/中/高会作为 reasoning_effort 发出去，下一句话生效。"""
        key = (key or "auto").strip()
        try:
            self.fw.set_ai_config(reasoning_effort=key)
        except Exception as e:  # noqa: BLE001 写盘失败要能看见
            self._notify(f"推理等级保存失败：{e}", ok=False)
            return
        label = dict(config.REASONING_EFFORTS).get(key, key)
        self._notify(f"推理等级已设为「{label}」，仅支持的模型 / 网关生效")

    def _ask_custom_model(self):
        """手输网关上的模型名（Flash / Pro / V3 这类官方清单里没有的名字）。"""
        name, ok = QInputDialog.getText(
            self, "自定义模型名",
            "填你接口地址上真实存在的模型名（例如 flash / pro / deepseek-v3）：")
        name = (name or "").strip()
        if ok and name:
            self._on_model_changed(name)

    def _on_model_changed(self, name):
        """菜单里选中某个模型后提交；失败要回滚到真实生效值。"""
        name = (name or "").strip()
        if not name or name == config.DEEPSEEK_MODEL:
            self._sync_model_combo()
            return
        try:
            self.fw.set_ai_config(model=name)
        except Exception as e:  # noqa: BLE001 配置写入失败要能看见
            self._notify(f"切换模型失败：{e}", ok=False)
            self._sync_model_combo()
            return
        self._model_switch.setText(self._model_label(name))
        self._notify(f"已切换到 {name}，下一句话就用它")

    def _sync_model_combo(self):
        """设置窗口里改过模型后，把聊天栏这块对齐到真实生效值。"""
        want = self._model_label(config.DEEPSEEK_MODEL)
        if self._model_switch.text() != want:
            self._model_switch.setText(want)

    # ---------------- 语音输入 ----------------
    def _toggle_voice(self):
        """麦克风按钮：第一次点开始录音，第二次点结束并转写。"""
        from framework import voice_recorder

        worker = getattr(self, "_voice_worker", None)
        if worker is not None and worker.isRunning():
            self._notify("上一段还在识别，稍等一下", ok=False)
            return

        if self._recorder is None:
            rec = voice_recorder.Recorder()
            try:
                rec.start()
            except Exception as e:  # noqa: BLE001 缺依赖/没设备都要提示
                self._notify(str(e), ok=False)
                return
            self._recorder = rec
            self._voice_btn.setProperty("recording", "true")
            _repolish(self._voice_btn)
            self._voice_btn.setToolTip("正在录音，再点一次结束")
            self._notify("开始录音，再点一次结束（最长 60 秒）")
            QTimer.singleShot(60000, self._auto_stop_voice)
            return

        rec = self._recorder
        self._recorder = None
        self._voice_btn.setProperty("recording", "false")
        _repolish(self._voice_btn)
        self._voice_btn.setToolTip(
            "语音输入：点一下开始录音，再点一下结束并转成文字")
        try:
            wav = rec.stop()
        except Exception as e:  # noqa: BLE001
            self._notify(f"录音失败：{e}", ok=False)
            return
        if len(wav) < 16000:                      # 不到半秒，基本是误触
            self._notify("录音太短，说完再点结束", ok=False)
            return

        worker = _VoiceTranscribeWorker(wav, self)
        worker.done.connect(self._on_voice_text)
        worker.start()
        self._voice_worker = worker
        self._voice_btn.setEnabled(False)
        self._notify("正在识别…")

    def _auto_stop_voice(self):
        if getattr(self, "_recorder", None) is not None:
            self._toggle_voice()

    def _on_voice_text(self, text, err):
        self._voice_btn.setEnabled(True)
        self._voice_worker = None
        if err:
            self._notify("语音识别失败：" + err, ok=False)
            return
        text = (text or "").strip()
        if not text:
            self._notify("没听清，再说一次？", ok=False)
            return
        cur = self._chat_input.text().strip()
        self._chat_input.setText((cur + " " + text).strip() if cur else text)
        self._chat_input.setFocus()
        self._notify("已转成文字，检查后再回车发送")

    def _await_reply(self):
        """指令已发出：底栏常亮「正在思考」，直到回复落进历史。

        长回答（尤其命中截断重试）可能要几十秒；6 秒就消失的提示会让人
        以为消息没发出去。这里改成常亮，收到回复再收掉。
        """
        self._awaiting_reply = True
        self._sync_send_button()          # 发送键 → 停止方块
        self._feedback_timer.stop()
        self._feedback.setText("凌零正在思考…（长回答可能需要几十秒）")
        self._feedback.setProperty("role", "good")
        _repolish(self._feedback)
        self._show_thinking()
        # 兜底计时必须长于「单次请求超时 × (重试次数 + 1)」。以前写死 180s，
        # 而 AI 侧 90s × 3 次 = 270s，模型还在重试界面就先报超时，用户以为
        # 失败了，其实下一步回复马上就到。
        budget = int(config.AI_TIMEOUT) * (int(config.AI_MAX_RETRIES) + 1) + 30
        QTimer.singleShot(budget * 1000, self._clear_awaiting)

    def _clear_awaiting(self):
        """兜底：模型超时或失败时，别让「正在思考」永远挂着。"""
        if not self._awaiting_reply:
            return
        self._awaiting_reply = False
        self._sync_send_button()          # 回到发送箭头
        self._hide_thinking()
        self._notify("等了太久还没回复，可再试一次（网络慢或模型在重试）",
                     ok=False)

    def _show_thinking(self):
        """在对话流末尾挂一个「正在思考」占位气泡，三点循环。

        回复落进历史后由 _refresh_chat 清掉，超时由 _clear_awaiting 清掉。
        """
        if getattr(self, "_thinking_row", None) is not None:
            return
        row = QWidget()
        col = QVBoxLayout(row)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        meta = QLabel("凌零")
        meta.setObjectName("bubbleMeta")
        col.addWidget(meta, 0, Qt.AlignLeft)

        steps_host = QWidget()
        steps_host.setObjectName("stepCard")
        steps_host.setAttribute(Qt.WA_StyledBackground, True)
        steps_host.setFixedWidth(520)
        host_layout = QVBoxLayout(steps_host)
        host_layout.setContentsMargins(14, 10, 14, 12)
        host_layout.setSpacing(6)
        label = QLabel("正在思考")
        label.setObjectName("stepTitleLive")
        label.setTextFormat(Qt.PlainText)
        # 三点动画只该改这几个字，不该改控件尺寸：宽度不定的话，每 420ms
        # 的 setText 都会让整条对话流重排一次（实测 7ms/次，一直在抖）。
        label.setFixedWidth(150)
        host_layout.addWidget(label, 0, Qt.AlignLeft)
        steps_box = QVBoxLayout()
        steps_box.setContentsMargins(0, 2, 0, 0)
        steps_box.setSpacing(4)
        host_layout.addLayout(steps_box)
        col.addWidget(steps_host, 0, Qt.AlignLeft)
        self._thinking_steps_box = steps_box

        self._chat_layout.insertWidget(self._chat_layout.count() - 1, row)
        self._thinking_row = row
        self._thinking_label = label
        self._thinking_dots = 0
        timer = QTimer(self)
        timer.timeout.connect(self._tick_thinking)
        timer.start(420)
        self._thinking_timer = timer
        self._render_steps()
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _on_plan_requested(self, steps):
        """框架请求在工作台内确认计划（不进桌宠浮窗）。"""
        self._pending_plan_steps = [str(s) for s in (steps or [])]
        QTimer.singleShot(0, self._refresh_chat)

    def _confirm_pending_plan(self):
        self._pending_plan_steps = None
        self.fw._confirm_plan()

    def _cancel_pending_plan(self):
        self._pending_plan_steps = None
        self.fw._cancel_plan()

    def _on_agent_step(self, stage: str, detail: str = ""):
        """框架推送的处理阶段：追加到「正在思考」气泡里逐步展示。"""
        if self._turn_steps and self._turn_steps[-1] == (stage, detail):
            return
        self._turn_steps.append((stage, detail))
        self._render_steps()
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _render_steps(self):
        """按 _turn_steps 重绘步骤列表：最新一条是进行中，其余打勾。"""
        box = getattr(self, "_thinking_steps_box", None)
        if box is None:
            return
        while box.count():
            item = box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        total = len(self._turn_steps)
        details = []
        for index, (stage, detail) in enumerate(self._turn_steps):
            # 最后一步是「进行中」，用强调色；其余已完成用常规色
            _head, sub = _add_step_row(box, stage, detail, 1,
                                       live=index == total - 1)
            if sub is not None:
                details.append(sub)
        self._fit_step_details(details)

    @staticmethod
    def _fit_step_details(labels):
        """给「正在思考」卡里的细节行算死高度（原因同 _StepCard._fit_rows）。

        这层是 卡片 → 气泡列 → 滚动区 三层嵌套，heightForWidth 传不下去，
        一段四五行的推理只分到两行高，最后一行会被卡片底边切掉。
        """
        for label in labels:
            label.ensurePolished()    # QSS 字号生效后再量，否则少算一行
            # 卡片固定 520 宽，减左右 14+14 边距，再减 stepDetail 的
            # padding-left: 14px，剩下的才是真正能排字的宽度
            height = _wrapped_text_height(label.font(), label.text(),
                                          520 - 28 - _STEP_DETAIL_PAD)
            label.setFixedHeight(height + 4)

    def _tick_thinking(self):
        """三点循环：正在思考 / · / ·· / ···"""
        self._thinking_dots = (self._thinking_dots + 1) % 4
        label = getattr(self, "_thinking_label", None)
        if label is None:
            return
        dots = "·" * self._thinking_dots
        label.setText("正在思考" + (" " + dots if dots else ""))

    def _hide_thinking(self):
        """移除占位气泡并停掉动画（重复调用安全）"""
        timer = getattr(self, "_thinking_timer", None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
        self._thinking_timer = None
        row = getattr(self, "_thinking_row", None)
        if row is not None:
            row.hide()
            row.setParent(None)
            row.deleteLater()
        self._thinking_row = None
        self._thinking_label = None
        self._thinking_steps_box = None

    def _pick_file(self):
        """弹系统文件框（可多选），把选中文件加入附件区（不自动发送）。"""
        from . import file_picker

        picked = file_picker.pick_files(self)
        if not picked:
            return
        self._attach_paths(picked)

    def _pick_dir(self):
        """弹系统目录框，把选中文件夹加入附件区（不自动发送）。"""
        dir_path = QFileDialog.getExistingDirectory(
            self, "选择文件夹", os.path.expanduser("~"))
        if not dir_path:
            return
        self._attach_paths([dir_path])

    def _new_conversation(self):
        """开一条新对话：旧的保留在标签里，随时切回来。

        以前这里是「清空当前对话记录」，一开新对话旧的就没了；现在多会话，
        新建只是多开一条，不需要确认框，也不会弄丢任何记录。
        """
        if getattr(self.fw, "_busy", False):
            self._notify("这一轮还没结束，等它说完再新建对话", ok=False)
            return
        current = next((s for s in self.fw.memory.sessions()
                        if s["current"]), None)
        if current is not None and not current["count"]:
            self.switch_page(page_index("chat"))
            self._focus_command()
            self._notify("当前已经是新对话，直接说就行")
            return
        self.fw.memory.new_session()
        self._rendered_session = None
        self._refresh_chat()
        self.switch_page(page_index("chat"))
        self._focus_command()
        self._notify("已新建对话，之前那条随时切回来")

    def _focus_command(self):
        self._chat_input.setFocus()
        self._chat_input.selectAll()

    @staticmethod
    def _msg_sig(item: dict) -> tuple:
        """一条历史消息的渲染特征：内容没变就不必重建它的气泡。"""
        return (item.get("role") or "", item.get("ts") or 0,
                str(item.get("content") or ""))

    def _chat_sync_plan(self, sigs):
        """这次刷新能复用多少旧气泡：返回 (模式, 丢掉几条, 从第几条开始补)。

        * append：旧消息一条不差地还在，只补尾部——日常一轮对话就是这种；
        * slide ：历史超过 60 条上限、前面滚出去几条，后面仍然对得上；
        * full  ：清空对话、换主题、内容被改写，只能整表重建。
        整表重建 60 条要 120ms，增量补一两条只要几毫秒。
        """
        old = [entry[0] for entry in self._msg_entries]
        if not old:
            return "full", 0, 0
        if len(sigs) >= len(old) and sigs[:len(old)] == old:
            return "append", 0, len(old)
        # 从长到短找「旧尾巴 == 新开头」，命中就只丢掉前面滚出去的那几条
        for keep in range(min(len(old), len(sigs)), 0, -1):
            if old[-keep:] == sigs[:keep]:
                return "slide", len(old) - keep, keep
        return "full", 0, 0

    @staticmethod
    def _drop_entry_widgets(entry):
        for widget in (entry[2], entry[3]):
            if widget is None:
                continue
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()

    def _drop_chat_tail_rows(self):
        """只拆尾部动态行（证据卡 / 计划卡），消息气泡原样保留。"""
        for attr in ("_evidence_row", "_plan_card_row"):
            row = getattr(self, attr, None)
            setattr(self, attr, None)
            if row is not None:
                row.hide()
                row.setParent(None)
                row.deleteLater()

    def _clear_chat_rows(self):
        """清空整个对话流（保留末尾的 stretch 弹簧）。"""
        self._drop_chat_tail_rows()
        while self._chat_layout.count() > 1:
            item = self._chat_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                # 只 deleteLater 不够：事件循环处理前它仍挂在父控件上按旧几何
                # 绘制，切页/连续刷新时会看到新旧气泡和证据卡叠在一起。
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._bubble_rows = []
        self._msg_entries = []
        self._rendered_day = None
        # 空状态会把末尾弹簧的拉伸权重让出去（见 _refresh_chat），这里复位
        self._chat_layout.setStretch(0, 1)

    def _append_chat_message(self, item: dict, sig) -> list:
        """把一条历史消息渲染进对话流，返回记账条目（下次刷新据此复用）。"""
        ts = item.get("ts") or 0
        day = time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else None
        sep = None
        if day and day != self._rendered_day:
            sep = self._make_day_separator(day)
            self._chat_layout.insertWidget(self._chat_layout.count() - 1, sep)
            self._rendered_day = day
        row, bubble, text = self._add_bubble(
            item.get("role", ""), str(item.get("content", "")), ts,
            item.get("meta") or {})
        return [sig, day, sep, row, bubble, text]

    def _refresh_chat(self):
        # 当前会话变了（新建/切换/删除）：不能增量对比，必须整屏重建
        self._sync_send_button()
        sid = self.fw.memory.current_session_id()
        session_changed = getattr(self, "_rendered_session", None) != sid
        self._rendered_session = sid
        self._refresh_conv_bar()
        # 回复已落进历史：收掉底栏常亮的「正在思考」
        full_history = list(getattr(self.fw.memory, "history", []) or [])
        if self._awaiting_reply and full_history and \
                full_history[-1].get("role") == "assistant":
            self._awaiting_reply = False
            self._sync_send_button()      # 回复到了：换回发送箭头
            feedback = getattr(self, "_feedback", None)
            if feedback is not None:
                feedback.clear()
        self._hide_thinking()

        history = full_history[-60:]
        sigs = [self._msg_sig(item) for item in history]
        mode, drop, start = self._chat_sync_plan(sigs)
        if session_changed:
            mode, drop, start = "full", 0, 0
        if mode == "full":
            self._clear_chat_rows()
            if not history:
                # 空对话页占满整条对话流并垂直居中，不能贴在顶上留一大片黑
                self._chat_layout.insertWidget(0, self._build_chat_empty(), 1)
                self._chat_layout.setStretch(self._chat_layout.count() - 1, 0)
        else:
            self._drop_chat_tail_rows()
        if mode == "slide":
            for entry in self._msg_entries[:drop]:
                self._drop_entry_widgets(entry)
            del self._msg_entries[:drop]
            # 上面那条消息已经滚出屏幕了，首条气泡得补回一个日期分隔
            if self._msg_entries and self._msg_entries[0][2] is None:
                first = self._msg_entries[0]
                sep = self._make_day_separator(first[1])
                index = self._chat_layout.indexOf(first[3])
                self._chat_layout.insertWidget(max(0, index), sep)
                first[2] = sep
        for item, sig in zip(history[start:], sigs[start:]):
            self._msg_entries.append(self._append_chat_message(item, sig))
        self._bubble_rows = [(e[4], e[5]) for e in self._msg_entries
                             if e[4] is not None]
        self._refit_width = self._bubble_max_w()   # 气泡刚按当前宽度量过
        # 最近一次本机读取的证据卡：只说「读完了」用户无从判断读了什么
        log = self._read_log()
        if log:
            self._evidence_row = self._insert_evidence_card(log[-1])
        # 仍在等待回复（例如等待期间切页刷新）：重新挂上思考气泡
        if self._awaiting_reply:
            self._show_thinking()
        # 待确认的计划：在工作台对话流里就地给确认卡，不弹桌宠浮窗
        if self._pending_plan_steps:
            card = _PlanAskCard(self._pending_plan_steps,
                                on_confirm=self._confirm_pending_plan,
                                on_cancel=self._cancel_pending_plan)
            self._chat_layout.insertWidget(self._chat_layout.count() - 1, card)
            self._plan_card_row = card
        # 滚动到底部
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    @staticmethod
    def _make_day_separator(day: str) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(theme.SP["s"])
        for _ in range(2):
            line = QFrame()
            line.setObjectName("hline")
            line.setFrameShape(QFrame.HLine)
            line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            h.addWidget(line)
        lab = QLabel(day)
        lab.setObjectName("bubbleMeta")
        h.insertWidget(1, lab)
        return row

    def _add_bubble(self, role: str, content: str, ts: float = 0,
                    meta: dict = None):
        """渲染一条消息，返回 (行控件, 气泡, 气泡文本)。

        气泡/文本回给增量渲染记账用（宽度重排只认气泡），系统提示没有气泡，
        返回 (行控件, None, None)。
        """
        is_me = role == "user"
        align = Qt.AlignRight if is_me else Qt.AlignLeft
        who = "你" if is_me else "凌零"
        # 回复出自哪边（本地模型 / 云端模型 / 离线规则）：标出来，
        # 否则用户分不清这句是本机跑的还是云端跑的
        provider = ""
        if not is_me and isinstance(meta, dict):
            provider = str(meta.get("provider") or "")
        stamp = ("  ·  " + time.strftime("%m-%d %H:%M", time.localtime(ts))
                 if ts else "")
        meta_text = who + (("  ·  " + provider) if provider else "") + stamp
        meta_label = QLabel(meta_text)
        meta_label.setObjectName("bubbleMeta")
        # 自己打的字原样显示（附件指令只显示文件名）；模型回复里的 <p>
        # 是我们自己的排版约定，转成纯文本
        text = _pretty_user_text(content) if is_me else plain_text(content)
        # 系统事件（文档已生成 / 提醒触发等）不占气泡，改走通栏弱化提示
        if not is_me and text.startswith("[系统]"):
            return self._insert_system_note(text, ts), None, None
        text = _soft_break(text)
        bubble = QLabel(text)
        bubble.setTextFormat(Qt.PlainText)
        bubble.setObjectName("bubbleMe" if is_me else "bubbleAi")
        bubble.setWordWrap(True)
        bubble.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._fit_bubble(bubble, text)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        col.addWidget(meta_label, 0, align)
        # 思考过程在回复上方：用户先看到「怎么想的」，再看到结果
        if not is_me and isinstance(meta, dict):
            steps = meta.get("steps")
            if isinstance(steps, list) and steps:
                col.addWidget(_StepCard(steps), 0, align)
        col.addWidget(bubble, 0, align)
        # 本轮产出的截图/标注图：直接在对话流里给缩略图，点开看大图，
        # 不让用户拿着一串 data/vision_locate 路径自己去翻文件
        if not is_me and isinstance(meta, dict):
            for image_path in meta.get("images") or []:
                thumb = self._make_image_thumb(str(image_path))
                if thumb is not None:
                    col.addWidget(thumb, 0, align)
        container = QWidget()
        container.setLayout(col)
        # 插到末尾弹簧之前
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, container)
        return container, bubble, text

    def _make_image_thumb(self, path: str):
        """生成对话页缩略图：读不出图就静默跳过，不把对话流弄断。"""
        pixmap = QPixmap(path)
        if pixmap.isNull() or pixmap.width() <= 0:
            return None
        max_w = min(420, max(200, self._bubble_max_w()))
        scaled = pixmap
        if scaled.width() > max_w:
            scaled = scaled.scaledToWidth(max_w, Qt.SmoothTransformation)
        if scaled.height() > 320:
            scaled = scaled.scaledToHeight(320, Qt.SmoothTransformation)
        thumb = _ClickableImage()
        thumb.setObjectName("imageThumb")
        thumb.setPixmap(scaled)
        thumb.setCursor(Qt.PointingHandCursor)
        thumb.setToolTip("点击查看大图")
        thumb.clicked.connect(lambda p=path: self._open_image(p))
        return thumb

    def _open_image(self, path: str):
        """工作台内的大图查看：自适应窗口，另有「用系统程序打开」。"""
        pixmap = QPixmap(path)
        if pixmap.isNull():
            QMessageBox.warning(self, "打不开图片",
                                f"这个文件读不出来：\n{path}")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(os.path.basename(path) or "查看图片")
        dialog.resize(min(1000, pixmap.width() + 48),
                      min(760, pixmap.height() + 96))
        layout = QVBoxLayout(dialog)

        view = QLabel()
        view.setAlignment(Qt.AlignCenter)
        view.setPixmap(pixmap.scaled(
            dialog.size() - QSize(48, 88),
            Qt.KeepAspectRatio, Qt.SmoothTransformation))
        scroll = QScrollArea()
        scroll.setWidget(view)
        scroll.setWidgetResizable(True)
        scroll.setAlignment(Qt.AlignCenter)
        layout.addWidget(scroll, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        open_btn = QPushButton("用系统程序打开")
        open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(dialog.accept)
        row.addWidget(open_btn)
        row.addWidget(close_btn)
        layout.addLayout(row)
        dialog.exec_()

    def _insert_system_note(self, text: str, ts: float):
        """系统事件用一条通栏弱化提示呈现，不占气泡、不抢对话注意力。

        历史里连续写进多条「已生成文档 / 提醒触发」这类状态时，若每条都
        当成气泡弹出来会非常吵；这里统一降成一条小号灰字、左对齐、可选中，
        长文件路径也能靠零宽空格正常换行，不再被横向裁掉。
        """
        stamp = ("  ·  " + time.strftime("%m-%d %H:%M", time.localtime(ts))
                 if ts else "")
        body = _soft_break(text) + stamp
        lab = QLabel(body)
        lab.setObjectName("systemNote")
        lab.setWordWrap(True)
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        # 预留足够高度，避免首帧按单行高度布局、第二行被裁掉
        lab.ensurePolished()
        inner = max(120, self._bubble_max_w() - 24)
        need_h = _wrapped_text_height(lab.font(), body, inner) + 12
        lab.setMinimumHeight(need_h)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(lab, 0, Qt.AlignLeft)
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, row)
        return row

    def _insert_evidence_card(self, ev: dict):
        """对话页里附一张卡：列了几项、读了几页、跳过什么、截断到多少字。"""
        lines = ["读取证据 · %s" % ev.get("name", "本机文件")]
        lines += self._evidence_lines([ev])
        body = "\n".join(lines)
        lab = QLabel(body)
        lab.setObjectName("grantEvidenceCard")
        lab.setWordWrap(True)
        lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
        # 和气泡同理：wordWrap 的 QLabel 在水平布局里 minimumSizeHint 很小，
        # 只给 maximumWidth 会被挤成一条窄列。这里按字体度量把宽高算死。
        lab.ensurePolished()
        width = min(620, self._bubble_max_w())
        pad_x = theme.DIM["bubble_pad_x"]
        need_h = _wrapped_text_height(lab.font(), body,
                                      max(80, width - pad_x * 2))
        lab.setFixedSize(width, need_h + theme.DIM["bubble_pad_y"])
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(lab, 0, Qt.AlignLeft)
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, row)
        return row

    def _fit_bubble(self, bubble: QLabel, text: str):
        """气泡宽和高都自己算死：宽度按文本实测收缩，最多占可视宽的 ratio。

        只写 setMaximumWidth + addStretch 不够：自动换行的 QLabel 在水平
        布局里 minimumSizeHint 很小，会被挤成一条窄列，长句反而更难读。
        高度也不能指望 heightForWidth——它传不过容器这层嵌套布局，实测
        两行的句子只给一行高，第二行被裁掉。
        """
        bubble.ensurePolished()   # 让 QSS 的 font-size/padding 先生效，否则量的是默认字体
        fm = QFontMetrics(bubble.font())
        pad_x = theme.DIM["bubble_pad_x"]
        text_x = theme.DIM["bubble_text_x"]

        # 给 natural 加上 18px 安全余量，防止不同 DPI 缩放、字体渲染引擎差异
        # 导致中英文混排最后几个字被挤出 setFixedSize 边界。
        natural = fm.boundingRect(
            QRect(0, 0, 16777215, 16777215),
            Qt.TextWordWrap | Qt.AlignLeft, text).width() + pad_x + 18

        width = max(theme.SP["xxl"], min(natural, self._bubble_max_w()))
        inner = max(20, width - text_x)
        # 高度用 QTextDocument 精确测量：boundingRect 对多行文本少算行间距，
        # 长回复最后几行会被气泡底边拦腰截断。
        lines = _wrapped_text_height(bubble.font(), text, inner)
        bubble.setFixedSize(width, lines + theme.DIM["bubble_pad_y"])

    def _bubble_max_w(self) -> int:
        base = self._chat_scroll.viewport().width() or self.width()
        floor = min(theme.DIM["bubble_min_w"], max(200, base - 40))
        return max(int(base * theme.DIM["bubble_max_ratio"]), floor)

    def _refit_bubbles(self):
        """按当前可视宽重排气泡。

        只在宽度真的变了的时候才排：一屏 60 个气泡重排一次要 7ms，
        拖动窗口时这个回调会被连续触发，宽度没变就没必要重算。
        """
        rows = getattr(self, "_bubble_rows", None)
        if not rows:
            return
        width = self._bubble_max_w()
        if width == self._refit_width:
            return
        self._refit_width = width
        for bubble, text in rows:
            self._fit_bubble(bubble, text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # 拖动/最大化时 resizeEvent 会连续来几十次，防抖后再统一重排
        timer = getattr(self, "_refit_timer", None)
        if timer is not None and getattr(self, "_bubble_rows", None):
            timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        # 窗口真正拿到 HWND 后才能改 DWM 属性；去的是那圈系统白边
        _polish_native_frame(self)

    def _scroll_chat_to_bottom(self):
        bar = self._chat_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    # ---------------- 页面：自我进化（长期记忆 + 偏好 + 规则） ----------------
    def _build_evolve_page(self, hint):
        """所有「凌零记住的东西」就是一张列表，不再拆成三块。

        长期记忆、偏好、规则本质上都是同一件事：从聊天里学到、下次要用的
        经验——就像做错题后记下正确解法，下次不再错。所以这里只有一张
        「记忆」表：类型列说明它是事实、喜好还是踩坑经验，顶部可按类型收窄、
        可搜索，底下能删能清空，也能整包导出带到另一台电脑。
        """
        page, v = self._page_shell(hint)

        head = QWidget()
        hv = QHBoxLayout(head)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(theme.SP["s"])
        self._evolve_summary = QLabel("")
        self._evolve_summary.setObjectName("cardTitle")
        self._evolve_summary.setWordWrap(True)
        hv.addWidget(self._evolve_summary, 1)
        hv.addWidget(self._ghost("整理最近对话", self._digest_session, "sparkle"))
        hv.addWidget(self._ghost("导出记忆…", self._export_memory, "open"))
        hv.addWidget(self._ghost("导入记忆…", self._import_memory, "folder"))
        v.addWidget(head)

        # 筛选条：默认「全部」；三类记忆只在这里收窄，不值得各占一张表
        self._memory_filter = "all"
        self._memory_chips = {}
        row = QWidget()
        rh = QHBoxLayout(row)
        rh.setContentsMargins(0, 0, 0, 0)
        rh.setSpacing(theme.SP["xs"])
        for key, text in (("all", "全部"), ("fact", "事实"),
                          ("pref", "喜好"), ("rule", "经验"),
                          ("playbook", "攻略")):
            chip = QPushButton(text)
            chip.setObjectName("capChip")
            chip.setCheckable(True)
            chip.setChecked(key == "all")
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _c, k=key: self._set_memory_filter(k))
            self._memory_chips[key] = chip
            rh.addWidget(chip)
        rh.addStretch(1)
        self._memory_search = QLineEdit()
        self._memory_search.setObjectName("memorySearch")
        self._memory_search.setPlaceholderText("搜索记忆内容…")
        self._memory_search.setClearButtonEnabled(True)
        self._memory_search.setFixedWidth(240)
        self._memory_search.textChanged.connect(lambda _t: self._refresh_evolve())
        rh.addWidget(self._memory_search)
        v.addWidget(row)

        self._memory_table = self._table(
            ["类型", "记忆内容", "来源", "置信度", "命中"])
        # 类型列画成圆角小卡片（有底、有边、有内边距），而不是纯色文字
        self._memory_table.setItemDelegateForColumn(
            0, _TagDelegate(self._memory_table))
        # 记忆是要读的内容，不是代码/ID：一律换行显示全，不做省略号截断
        self._memory_table.setWordWrap(True)
        self._memory_table.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeToContents)
        hh = self._memory_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        for col in (2, 3, 4):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        # 双击看全文：攻略的步骤和坑在表格里塞不下，单开一个只读窗
        self._memory_table.itemDoubleClicked.connect(
            lambda _i: self._show_memory_detail())
        v.addWidget(self._table_zone(
            self._memory_table, "sparkle", "还没有记忆",
            "凌零会在聊天里自动记下：你让它记住的事、你的喜好，"
            "以及它自己踩过并改正过的坑。"), 1)

        v.addWidget(self._button_row(
            self._ghost("删除选中", self._delete_evolve_row, "trash"),
            self._ghost("清空全部记忆", self._clear_memory, "x-circle")))
        return page, self._refresh_evolve

    def _set_memory_filter(self, key: str):
        """筛选 chip 互斥：一次只看一类，或看全部。"""
        self._memory_filter = key if key in self._memory_chips else "all"
        for k, chip in self._memory_chips.items():
            chip.setChecked(k == self._memory_filter)
        self._refresh_evolve()

    def _memory_items(self, facts, prefs, rules, playbooks=None) -> list:
        """把四个 Store 投影成同一种「记忆条目」，列表只认这一种结构。

        payload 是删除时要用的真实句柄：事实用下标、偏好用 key、规则用 id，
        界面上显示什么文案都不影响它。
        """
        items = []
        for index, text in enumerate(facts):
            items.append({
                "kind": "fact", "kind_label": "事实", "text": str(text),
                "source": "你让我记住", "conf": "—", "hits": "—",
                "payload": index, "color": theme.T("TEXT2", self._theme)})
        for p in prefs:
            items.append({
                "kind": "pref", "kind_label": "喜好",
                "text": describe_item(p),
                "source": self._pref_source_label(p.get("source")),
                "conf": p.get("confidence", ""), "hits": p.get("hits", 0),
                "payload": p.get("key", ""),
                "color": theme.T("ACCENT", self._theme)})
        for r in rules:
            state = "生效" if r.get("enabled") else "已停用"
            items.append({
                "kind": "rule", "kind_label": "经验",
                "text": FAMILY_LABELS.get(r.get("family"),
                                          r.get("family", "")),
                "source": "踩坑归纳 · %s" % state,
                "conf": r.get("confidence", ""),
                "hits": r.get("triggers", 0),
                "payload": r.get("id", ""),
                "color": theme.T("GOOD", self._theme)})
        # 攻略：篇幅比前几类长（步骤 + 坑），列表里只放摘要，
        # 双击那一行看全文——表格里塞满命令会变成一堵墙。
        for p in (playbooks or []):
            steps = len(p.get("steps") or [])
            traps = len(p.get("traps") or [])
            state = "" if p.get("enabled", True) else " · 已停用"
            items.append({
                "kind": "playbook", "kind_label": "攻略",
                "text": str(p.get("title") or ""),
                "source": "走过弯路后整理 · %d 步%s%s"
                          % (steps, "、%d 个坑" % traps if traps else "", state),
                "conf": p.get("confidence", ""),
                "hits": p.get("uses", 0),
                "payload": p.get("id", ""),
                "color": theme.T("ACCENT_HOVER", self._theme)})
        return items

    def _selected_key(self, table, col=0):
        rows = table.selectionModel().selectedRows() if table.selectionModel() else []
        if not rows:
            return None
        item = table.item(rows[0].row(), col)
        return item.text() if item else None

    @staticmethod
    def _selected_row(table):
        rows = table.selectionModel().selectedRows() \
            if table.selectionModel() else []
        return rows[0].row() if rows else None

    @staticmethod
    def _pref_source_label(source) -> str:
        """来源列说人话：规则命中 / 模型归纳 / 从别处导入。"""
        return {"llm": "模型归纳", "import": "从别处导入"}.get(source, "规则命中")

    def _refresh_evolve(self):
        if not hasattr(self, "_memory_table"):
            return      # 页面还没建（懒加载），切过去时 refresh_current 会刷
        memory = getattr(self.fw, "memory", None)
        facts = list(getattr(memory, "facts", None) or []) if memory else []
        prefs_store = getattr(self.fw, "prefs", None)
        prefs = prefs_store.all() if prefs_store is not None else []
        rules_store = getattr(self.fw, "rules", None)
        rules = rules_store.all() if rules_store is not None else []
        pb_store = getattr(self.fw, "playbooks", None)
        playbooks = pb_store.all() if pb_store is not None else []

        items = self._memory_items(facts, prefs, rules, playbooks)
        # 一句话说清有多少、各是什么；长了会换行，和右侧导出按钮挤在一起
        self._evolve_summary.setText(
            "共 %d 条记忆：事实 %d · 喜好 %d · 经验 %d · 攻略 %d"
            % (len(items), len(facts), len(prefs), len(rules), len(playbooks)))

        # chip 上带条数：不用点开也知道哪一类有东西
        labels = {"all": "全部", "fact": "事实", "pref": "喜好",
                  "rule": "经验", "playbook": "攻略"}
        for key, chip in getattr(self, "_memory_chips", {}).items():
            count = len(items) if key == "all" else \
                len([i for i in items if i["kind"] == key])
            chip.setText("%s %d" % (labels[key], count))

        query = (self._memory_search.text() or "").strip() \
            if hasattr(self, "_memory_search") else ""
        kind = getattr(self, "_memory_filter", "all")
        rows = [it for it in items
                if (kind == "all" or it["kind"] == kind)
                and (not query or query.lower() in it["text"].lower())]

        table = self._memory_table
        table.setRowCount(len(rows))
        for i, it in enumerate(rows):
            values = [it["kind_label"], it["text"], it["source"],
                      it["conf"], it["hits"]]
            for j, val in enumerate(values):
                table.setItem(i, j, _cell(val))
            tag = table.item(i, 0)
            if tag is not None:      # 类型列：淡色底 + 同色字，像一枚标签
                color = QColor(it["color"])
                tag.setForeground(QBrush(color))
                tint = QColor(color)
                tint.setAlpha(28)
                tag.setBackground(QBrush(tint))
            body = table.item(i, 1)
            if body is not None:     # 删除时按真实句柄删，不靠界面文案
                body.setData(Qt.UserRole, (it["kind"], it["payload"]))
                body.setToolTip(it["text"])
        # 换行后的行高要重算，否则长记忆只露第一行，等于还是被截断
        table.resizeRowsToContents()
        self._sync_empty(table, len(rows))

    def _digest_session(self):
        """把最近这段对话整理成攻略（走 Framework 的提炼线程，不在界面线程调模型）。"""
        fn = getattr(self.fw, "request_playbook_from_session", None)
        if fn is None:
            self._notify("这个版本还没有攻略本", ok=False)
            return
        ok, why = fn()
        if ok:
            self._notify("开始整理了，理好我会告诉你；期间可以继续聊")
        else:
            self._notify(why or "整理不了这段对话", ok=False)

    def _show_memory_detail(self):
        """双击看全文：攻略列出步骤与坑，其它类型显示完整记忆内容。"""
        row = self._selected_row(self._memory_table)
        if row is None:
            self._notify("先选中一条再看", ok=False)
            return
        cell = self._memory_table.item(row, 1)
        data = cell.data(Qt.UserRole) if cell is not None else None
        if not data:
            return
        kind, payload = data
        title, text = "记忆内容", ""
        if kind == "playbook":
            books = getattr(self.fw, "playbooks", None)
            item = books.get(payload) if books is not None else None
            if not item:
                self._notify("这条攻略已经不在了", ok=False)
                return
            title = item.get("title") or "攻略"
            lines = []
            if item.get("problem"):
                lines.append("什么情况：%s" % item["problem"])
            if item.get("preconditions"):
                lines.append("前提：%s" % item["preconditions"])
            lines.append("")
            lines.append("步骤：")
            for i, step in enumerate(item.get("steps") or [], 1):
                lines.append("%d. %s" % (i, step))
            traps = item.get("traps") or []
            if traps:
                lines.append("")
                lines.append("坑（别这样做）：")
                lines.extend("- %s" % t for t in traps)
            text = "\n".join(lines)
        else:
            text = cell.text()
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.PlainText)
        box.setText(text)
        box.setStandardButtons(QMessageBox.Ok)
        box.exec_()

    def _delete_evolve_row(self):
        """删除选中那条记忆：按行上存着的 (类型, 句柄) 删，不猜。"""
        row = self._selected_row(self._memory_table)
        if row is None:
            self._notify("请先在列表里选中一条记忆", ok=False)
            return
        item = self._memory_table.item(row, 1)
        data = item.data(Qt.UserRole) if item is not None else None
        if not data:
            self._notify("这条记忆已失效，请刷新后重试", ok=False)
            return
        kind, payload = data
        removed = False
        if kind == "fact":
            memory = getattr(self.fw, "memory", None)
            removed = bool(memory is not None
                           and memory.forget_fact(int(payload)) is not None)
        elif kind == "pref":
            prefs = getattr(self.fw, "prefs", None)
            removed = bool(prefs is not None and payload and prefs.forget(payload))
        elif kind == "rule":
            rules = getattr(self.fw, "rules", None)
            removed = bool(rules is not None and payload and rules.forget(payload))
        elif kind == "playbook":
            books = getattr(self.fw, "playbooks", None)
            removed = bool(books is not None and payload and books.remove(payload))
        self._refresh_evolve()
        self._notify("已删掉这条记忆" if removed
                     else "没有删掉，这条可能已经不在了", ok=removed)

    def _clear_memory(self):
        memory = getattr(self.fw, "memory", None)
        facts = list(getattr(memory, "facts", None) or []) if memory else []
        prefs = getattr(self.fw, "prefs", None)
        rules = getattr(self.fw, "rules", None)
        books = getattr(self.fw, "playbooks", None)
        n_prefs = len(prefs.all()) if prefs is not None else 0
        n_rules = len(rules.all()) if rules is not None else 0
        n_books = len(books.all()) if books is not None else 0
        if not (facts or n_prefs or n_rules or n_books):
            self._notify("记忆本来就是空的，无需清空")
            return
        if not self._confirm(
                "清空记忆",
                "确定清空全部 %d 条记忆？"
                % (len(facts) + n_prefs + n_rules + n_books),
                "包含事实 %d 条、喜好 %d 条、经验 %d 条、攻略 %d 条；"
                "只清凌零学到的这些，不动对话记录与已生成的交付，此操作不可撤销。"
                % (len(facts), n_prefs, n_rules, n_books)):
            self._notify("已取消，未清空记忆")
            return
        if memory is not None:
            for index in range(len(facts) - 1, -1, -1):
                memory.forget_fact(index)
        if prefs is not None:
            prefs.clear()
        if rules is not None:
            rules.clear()
        if books is not None:
            books.clear()
        self._refresh_evolve()
        self._notify("已清空 %d 条记忆（事实 %d · 喜好 %d · 经验 %d · 攻略 %d）"
                     % (len(facts) + n_prefs + n_rules + n_books,
                        len(facts), n_prefs, n_rules, n_books))

    def _export_memory(self):
        """把三份记忆导成**一个**文件：换电脑时只需拷这一个。"""
        default = str(Path.home() / "Desktop" / evolve_memory.SUGGEST_NAME)
        path, _ = QFileDialog.getSaveFileName(
            self, "导出自我进化记忆", default, "凌零记忆 (*.json)")
        if not path:
            self._notify("已取消导出")
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            counts = evolve_memory.dump_to(path, self.fw)
        except Exception as e:      # noqa: BLE001 磁盘/权限问题要说清原因
            self._notify("导出失败：%s" % e, ok=False)
            return
        self._notify("已导出到 %s（记忆 %d · 偏好 %d · 规则 %d · 攻略 %d）"
                     % (path, counts["facts"], counts["preferences"],
                        counts["rules"], counts["playbooks"]))

    def _import_memory(self):
        """从另一台电脑的记忆文件继承：按内容合并，不覆盖本机已有的。"""
        path, _ = QFileDialog.getOpenFileName(
            self, "导入自我进化记忆", "", "凌零记忆 (*.json);;所有文件 (*)")
        if not path:
            self._notify("已取消导入")
            return
        try:
            added = evolve_memory.load_to(path, self.fw)
        except ValueError as e:     # 选错文件是常事，给一句人话就够
            self._notify("导入失败：%s" % e, ok=False)
            return
        except Exception as e:      # noqa: BLE001
            logger.warning(f"[Workspace] 导入记忆失败: {e}")
            self._notify("导入失败：%s" % e, ok=False)
            return
        self._refresh_evolve()
        self._notify("已导入：记忆 +%d · 偏好 +%d · 规则 +%d · 攻略 +%d"
                     % (added["facts"], added["preferences"], added["rules"],
                        added["playbooks"]))

    # ---------------- 页面：技能 ----------------
    def _build_skills_page(self, hint):
        page, v = self._page_shell(hint)
        self._skills_table = self._table(
            ["技能", "步骤", "需要参数", "重放次数", "来源"])
        hh = self._skills_table.horizontalHeader()
        for col in (1, 2, 3):
            hh.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        v.addWidget(self._table_zone(
            self._skills_table, "sparkle", "还没有可重放的技能",
            "让凌零跑一遍重复性流程，它会归纳成技能；也可以用下面两个按钮直接从"
            "文件或文件夹学习。"), 1)
        v.addWidget(self._button_row(
            self._ghost("从文件学习…", self._learn_skill_file, "file-text"),
            self._ghost("从文件夹学习…", self._learn_skill_dir, "folder"),
            self._ghost("重放选中", self._replay_selected_skill, "play"),
            self._ghost("删除选中", self._delete_skill, "trash")))
        return page, self._refresh_skills

    def _refresh_skills(self):
        store = getattr(self.fw, "skills", None)
        items = store.all() if store is not None else []
        self._skills_table.setRowCount(len(items))
        for i, s in enumerate(items):
            values = [s.get("name", ""), len(s.get("steps") or []),
                      "、".join(s.get("slots") or []) or "不需要",
                      s.get("used", 0), s.get("source", "") or "跑完自动保存"]
            for j, val in enumerate(values):
                self._skills_table.setItem(i, j, _cell(val))
        self._sync_empty(self._skills_table, len(items))

    def _learn_skill_file(self):
        from PyQt5.QtWidgets import QFileDialog
        from pathlib import Path
        path, _ = QFileDialog.getOpenFileName(
            self, "选择要学习的文件", "", "所有文件 (*)")
        if not path:
            return
        self.fw.request_skill_learn(path)
        self._notify("已开始读「%s」，归纳完会请你确认" % Path(path).name)

    def _learn_skill_dir(self):
        from PyQt5.QtWidgets import QFileDialog
        from pathlib import Path
        path = QFileDialog.getExistingDirectory(self, "选择要学习的文件夹")
        if not path:
            return
        self.fw.request_skill_learn(path)
        self._notify("已开始读「%s」，归纳完会请你确认" % Path(path).name)

    def _replay_selected_skill(self):
        name = self._selected_key(self._skills_table)
        if not name:
            self._notify("请先在表格里选中一条技能", ok=False)
            return
        self.fw.send_command(name)
        self._notify("已让凌零重放「%s」" % name)

    def _delete_skill(self):
        name = self._selected_key(self._skills_table)
        store = getattr(self.fw, "skills", None)
        if not name or store is None:
            self._notify("请先在表格里选中一条技能", ok=False)
            return
        if not self._confirm("删除技能", "确定删除技能「%s」？" % name,
                             "删除后要重新学一遍；不影响对话记录与规则。"):
            self._notify("已取消，未删除")
            return
        removed = store.remove(name)
        self._refresh_skills()
        self._notify("已删除技能「%s」" % name if removed
                     else "没找到这条技能，请刷新后重试", ok=bool(removed))

    def _on_skill_draft(self, draft):
        """后台归纳完 → 弹确认框 → 用户点头才入库。"""
        name = (draft or {}).get("name") or "未命名技能"
        steps = (draft or {}).get("steps") or []
        lines = ["%d. %s" % (i + 1, s.get("action", "?"))
                 for i, s in enumerate(steps)]
        detail = "\n".join(lines)
        if (draft or {}).get("reason"):
            detail = draft["reason"] + "\n\n步骤：\n" + detail
        if not _ConfirmDialog.ask(
                self, "归纳出一条技能",
                detail + "\n\n要存进技能库吗？",
                item_title="学到：「%s」" % name,
                item_note="%d 步 · 存进去以后可直接重放" % len(steps),
                ok_text="存进技能库"):
            self._notify("已放弃这条技能")
            return
        item, why = self.fw.commit_skill_draft(draft)
        self._refresh_skills()
        self._notify("已学会「%s」" % item["name"] if item
                     else "没存成：%s" % why, ok=bool(item))

    # ---------------- 页面：轨迹 ----------------
    def _build_trace_page(self, hint):
        page, v = self._page_shell(hint)
        self._trace_table = self._table(
            ["轮次", "事件", "动作", "失败", "tokens", "耗时(ms)"])
        self._trace_table.itemSelectionChanged.connect(self._show_turn_detail)
        self._detail_view = QTextBrowser()
        self._detail_view.setObjectName("detailView")
        # 可拖分割条：表格里轮次多时把详情压小，反之放大，不用二选一
        split = QSplitter(Qt.Vertical)
        split.setObjectName("traceSplit")
        split.addWidget(self._trace_table)
        split.addWidget(self._detail_view)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 3)
        split.setSizes([240, 330])
        v.addWidget(split, 1)
        v.addWidget(self._button_row(
            self._ghost("生成并打开时间线", self._generate_and_open_timeline,
                        "clock")))
        return page, self._refresh_trace

    def _refresh_trace(self):
        traj = getattr(self.fw, "trajectory", None)
        turns = traj.turns() if traj is not None else []
        self._trace_table.setRowCount(len(turns))
        for i, t in enumerate(turns):
            values = [t.get("turn_id", ""), t.get("events", 0),
                      len(t.get("actions") or []), len(t.get("failures") or []),
                      t.get("tokens", 0), t.get("duration_ms", 0)]
            for j, val in enumerate(values):
                self._trace_table.setItem(i, j, _cell(val))
        self._show_turn_detail()

    def _show_turn_detail(self):
        traj = getattr(self.fw, "trajectory", None)
        if traj is None:
            self._detail_view.setPlainText("轨迹子系统未启用：可在设置里打开「事件轨迹」。")
            return
        turn_id = self._selected_key(self._trace_table)
        if not turn_id:
            s = traj.summarize()
            if not s["turns"]:
                self._detail_view.setPlainText(
                    "还没有执行轨迹。发一句指令就会产生第一轮。")
                return
            self._detail_view.setPlainText(
                "共 %d 轮 / %d 事件 / 失败率 %.1f%% / token %d\n哈希链完整：%s"
                "\n\n点上面任意一行看这一轮的事件明细。"
                % (s["turns"], s["events"], s["failure_rate"] * 100,
                   s["tokens"], "是" if s["chain_ok"] else "否"))
            return
        events = traj.events(turn_id=turn_id)
        if not events:
            self._detail_view.setPlainText("这一轮没有记录到事件。")
            return
        lines = ["轮次 %s" % turn_id]
        for e in events:
            lines.append(
                "  #%-2s %-12s %-10s %s"
                % (e.get("seq"), e.get("kind"), e.get("action") or "-",
                   (e.get("note") or "")[:80]))
        self._detail_view.setPlainText("\n".join(lines))

    def generate_timeline(self) -> str:
        """把当前事件流渲染成单文件 HTML；返回路径，失败返回空串。"""
        traj = getattr(self.fw, "trajectory", None)
        if traj is None:
            return ""
        try:
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            if root not in sys.path:
                sys.path.insert(0, root)
            from tools import trace_view   # tools 是隐式命名空间包
            text = trace_view.render(traj.events(), traj.summarize())
            Path(self._timeline_path).write_text(text, encoding="utf-8")
            return self._timeline_path
        except Exception as e:      # noqa: BLE001 生成失败不影响主界面
            logger.warning(f"[Workspace] 时间线生成失败: {e}")
            return ""

    def _generate_and_open_timeline(self):
        """一个按钮做完「生成 + 打开」，并给出可见结果。

        以前拆成两个按钮：「生成时间线」只写文件、返回值被 PyQt 丢弃，
        点了像没反应；「打开时间线」失败时又完全静默。现在合并并反馈。
        """
        path = self.generate_timeline()
        if not path:
            self._notify("时间线生成失败：轨迹子系统未启用或渲染出错，详见日志",
                         ok=False)
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        self._notify("已生成并打开时间线：%s" % path)

    def _open_timeline(self):
        """保留给外部调用的兼容入口，界面上不再单独放这个按钮。"""
        self._generate_and_open_timeline()

    # ---------------- 页面：交付 ----------------
    def _build_deliveries_page(self, hint):
        page, v = self._page_shell(hint)
        self._delivery_list = QListWidget()
        self._delivery_list.setObjectName("deliveryList")
        self._delivery_list.itemDoubleClicked.connect(self._open_delivery)
        v.addWidget(self._table_zone(
            self._delivery_list, "deliveries", "还没有交付文件",
            "让凌零写文档、做图表，生成的文件会出现在这里，双击即可打开。"), 1)
        self._delivery_actions = self._button_row(
            self._ghost("打开选中文件", self._open_delivery, "open"),
            self._ghost("删除选中", self._delete_delivery, "trash"))
        v.addWidget(self._delivery_actions)
        return page, self._refresh_deliveries

    # 交付记录的 kind 是落盘时的产物类型标记（doc / xlsx / png …），
    # 这里按类型给一枚线框图标，比一串同名文件好看也更好扫
    _DELIVERY_ICONS = {
        "doc": "file-text", "docx": "file-text", "pdf": "file-text",
        "ppt": "file-text", "pptx": "file-text", "md": "file-text",
        "xlsx": "list", "xls": "list", "csv": "list",
        "png": "image", "jpg": "image", "jpeg": "image", "svg": "image",
        "html": "globe", "py": "code",
    }

    def _refresh_deliveries(self):
        self._delivery_list.clear()
        items = list(getattr(self.fw.tasks, "deliveries", []) or [])
        tint = theme.T("TEXT2", self._theme)
        for d in reversed(items):
            ts = time.strftime("%m-%d %H:%M",
                               time.localtime(d.get("ts", time.time())))
            kind = str(d.get("kind", "") or "")
            icon_name = self._DELIVERY_ICONS.get(kind.lower(), "file")
            entry = QListWidgetItem(
                icon(icon_name, tint, 16),
                "%s   ·   %s   ·   %s" % (d.get("name", ""), kind or "文件", ts))
            entry.setSizeHint(QSize(0, theme.DIM["table_row_h"]))
            self._delivery_list.addItem(entry)
        self._sync_empty(self._delivery_list, len(items))
        self._delivery_actions.setVisible(bool(items))

    def _open_delivery(self):
        row = self._delivery_list.currentRow()
        items = list(getattr(self.fw.tasks, "deliveries", []) or [])
        if not items or row < 0:
            self._notify("请先在列表里选中一份交付", ok=False)
            return
        idx = len(items) - 1 - row
        if not 0 <= idx < len(items):
            self._notify("这条交付记录已失效，请点顶栏「刷新本页」", ok=False)
            return
        d = items[idx]
        path = d.get("path", "")
        if path and os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
            self._notify("已打开：%s" % d.get("name", path))
        else:
            self._notify("文件已不在原位置：%s" % (path or "未记录路径"),
                         ok=False)

    def _delete_delivery(self):
        """删除选中的交付记录（只从清单移除，不删磁盘上的文件）"""
        row = self._delivery_list.currentRow()
        items = list(getattr(self.fw.tasks, "deliveries", []) or [])
        if not items or row < 0:
            self._notify("请先在列表里选中一份交付", ok=False)
            return
        # 列表倒序展示，第 row 行对应原始列表倒数第 row 条；remove_delivery 用 1 起始
        idx = len(items) - row
        if not 1 <= idx <= len(items):
            self._notify("这条交付记录已失效，请点顶栏「刷新本页」", ok=False)
            return
        d = items[idx - 1]
        name = d.get("name", "")
        path = d.get("path", "")
        if not self._confirm("删除交付", "确定删除交付记录「%s」？" % name,
                             "只从清单移除记录，不会删除磁盘上的文件"
                             + ("（%s）" % path if path else "")):
            self._notify("已取消，未删除")
            return
        removed = self.fw.tasks.remove_delivery(idx)
        self._refresh_deliveries()
        self._notify("已删除交付记录「%s」" % name if removed
                     else "没有删掉任何交付，请刷新后重试", ok=bool(removed))

    # ---------------- 读取证据（对话页与授权卡共用） ----------------
    @staticmethod
    def _evidence_lines(entries) -> list:
        """把读取证据压成人话：列了几项、读了几页、跳过什么、截断到多少字。"""
        lines = []
        for e in entries:
            bits = []
            if e.get("kind"):
                bits.append("类型 " + str(e["kind"]))
            if e.get("kind") == "batch":
                bits.append("批量共 %s 份，实读 %s 份"
                            % (e.get("total", "?"), e.get("listed", "?")))
                if e.get("limit"):
                    bits.append("每份最多 %s 字" % e["limit"])
            elif e.get("total") is not None:
                bits.append("目录共 %s 项，列了 %s 项"
                            % (e["total"], e.get("listed", "?")))
            if e.get("pages") is not None:
                bits.append("读了 %s 页" % e["pages"])
            if e.get("chars") is not None:
                bits.append("截到 %s 字" % e["chars"])
            if e.get("skipped"):
                bits.append("跳过 " + str(e["skipped"])[:60])
            if e.get("note"):
                bits.append(str(e["note"])[:80])
            if e.get("error"):
                bits.append("失败：" + str(e["error"])[:80])
            lines.append("• %s：%s" % (e.get("name", "本机文件"),
                                       "，".join(bits) or "已读入上下文"))
        return lines

    def _read_log(self) -> list:
        try:
            return list(self.fw.read_log() or [])
        except Exception:      # noqa: BLE001 老版本 Framework 可能没有这个方法
            return []

    # ---------------- 对话页右侧：内置网页（同一份会话的另一面）----------------
    def _build_web_panel(self):
        """对话页右边那块内置网页，与浏览器访问的是同一个 URL、同一份后端。

        只搭骨架：真正的 QWebEngineView 在第一次展开时才创建。两个原因：
        离线测试环境不该为一个不看的区域拉起浏览器内核；没装 PyQtWebEngine
        时要能降级成说明卡，而不是让整个工作台起不来。
        """
        from framework.api_service import API_BASE

        self._web_base = API_BASE

        panel = QWidget()
        panel.setObjectName("webPanel")
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)

        # 一条窄标题条：说明这是「内置网页」，右侧一个收起按钮
        head = QWidget()
        head.setObjectName("webPanelHead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(theme.SP["m"], theme.SP["xs"],
                              theme.SP["s"], theme.SP["xs"])
        hl.setSpacing(theme.SP["xs"])
        title = QLabel("内置网页")
        title.setObjectName("webPanelTitle")
        hl.addWidget(title)
        hl.addStretch(1)
        close = QToolButton()
        close.setObjectName("iconButton")
        close.setFixedSize(22, 22)
        close.setCursor(Qt.PointingHandCursor)
        close.setToolTip("收起内置网页")
        close.setIcon(icon("x", theme.T("TEXT3", self._theme), 13))
        close.clicked.connect(lambda: self._toggle_web_panel(False))
        hl.addWidget(close)
        pv.addWidget(head)

        self._web_host = QWidget(panel)
        self._web_host.setObjectName("webHost")
        host_layout = QVBoxLayout(self._web_host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        pv.addWidget(self._web_host, 1)

        # 降级态整块居中：图标 + 说明 + 一个真能点的按钮，
        # 而不是把一段报错文字丢在左上角
        self._web_fallback = QWidget()
        self._web_fallback.setObjectName("emptyState")
        fb = QVBoxLayout(self._web_fallback)
        fb.setContentsMargins(0, theme.SP["xl"], 0, theme.SP["xl"])
        fb.setSpacing(theme.SP["s"])
        fb.addStretch(1)
        mark = QLabel()
        mark.setObjectName("emptyStateMark")
        mark.setFixedSize(44, 44)
        mark.setAlignment(Qt.AlignCenter)
        mark.setPixmap(icon("globe", theme.T("TEXT3", self._theme), 20)
                       .pixmap(20, 20))
        fb.addWidget(mark, 0, Qt.AlignHCenter)
        self._web_placeholder = QLabel("")
        self._web_placeholder.setObjectName("emptyStateDesc")
        self._web_placeholder.setAlignment(Qt.AlignCenter)
        self._fit_wrapped(self._web_placeholder, 460)
        fb.addWidget(self._web_placeholder, 0, Qt.AlignHCenter)

        self._web_start_btn = self._ghost(
            "启动本地服务", self._start_web_service, "play")
        self._web_start_btn.hide()
        fb.addSpacing(theme.SP["xs"])
        fb.addWidget(self._web_start_btn, 0, Qt.AlignHCenter)
        fb.addStretch(1)
        host_layout.addWidget(self._web_fallback, 1)

        self._web_view = None
        self._web_ready = False
        self._web_retries = 0
        # 重试不能挂在 QTimer.singleShot 上：它不归任何窗口管，窗口关了还会
        # 继续回调到已销毁的控件上。测试里这条最长会追 10 次、跨 12 秒，
        # 打完正好落在别的用例中间，Windows 上直接报堆损坏（0xc0000374）。
        # 挂成自己的子定时器，随窗口一起消失；detach() 里再主动停一次。
        self._web_timer = QTimer(self)
        self._web_timer.setSingleShot(True)
        self._web_timer.timeout.connect(self._retry_web_view)
        # 打开工作台自动拉起网页台：单次子定时器，随窗口销毁，不卡开窗。
        self._web_autostarted = False
        self._autostart_timer = QTimer(self)
        self._autostart_timer.setSingleShot(True)
        self._autostart_timer.timeout.connect(self._start_web_service)
        return panel

    def _auto_start_web(self):
        """打开工作台后自动拉起本地网页台，不用用户手动点「启动本地服务」。

        延迟到窗口显示之后再起服务：不卡开窗；用子定时器，随窗口一起销毁，
        不会像 QTimer.singleShot 那样窗口关了还回调到已销毁控件。只自动一次。
        """
        if self._web_autostarted:
            return
        self._web_autostarted = True
        self._autostart_timer.start(400)

    def _start_web_service(self):
        """起本地服务并开始重试初始化内嵌浏览器（手动点按钮或自动拉起共用）。"""
        from framework.api_service import api_alive, start_api_in_thread

        self._web_start_btn.hide()
        self._set_web_note("正在启动本地网页台……")
        start_api_in_thread()
        self._web_retries = 0
        self._web_timer.start(1200)

    def _retry_web_view(self):
        """后台线程起服务需要时间，用定时器等非阻塞重试，不卡 Qt。"""
        from framework.api_service import api_alive

        self._web_retries += 1
        if api_alive():
            self._web_ready = False
            self._try_init_web_view()
            return
        if self._web_retries >= 10:
            self._set_web_note(
                "本地网页台没能启动。请检查 8000 端口是否被占用，"
                "或手动运行 python main.py --api 后刷新本页。")
            self._web_start_btn.show()
            return
        self._web_timer.start(1200)

    def _try_init_web_view(self):
        """懒加载内嵌浏览器：只在切到网页台时尝试，失败留说明不崩。"""
        if self._web_ready:
            return
        try:
            from PyQt5.QtWebEngineWidgets import QWebEngineView
        except ImportError as exc:
            self._web_ready = True
            # 这条分支有两种完全不同的原因，文案不能共用一句：
            # 真没装才让人 pip install；装了但起不来还喊装包，就是假话。
            if importlib.util.find_spec("PyQt5.QtWebEngineWidgets") is None:
                self._set_web_note(
                    "这个环境没有安装 PyQtWebEngine，工作台里无法内嵌网页台。\n"
                    "请执行 pip install PyQtWebEngine 后重启，"
                    "或直接用浏览器打开 %s/ 。" % self._web_base)
            else:
                self._set_web_note(
                    "PyQtWebEngine 是装着的，但内嵌浏览器没能初始化：\n%s\n"
                    "这一版要求用 python main.py（或启动助手.bat）启动，"
                    "启动时要在 QApplication 之前设好 AA_ShareOpenGLContexts；"
                    "临时可以先用浏览器打开 %s/ 。"
                    % (exc, self._web_base))
            logger.warning("[Workspace] 内嵌网页台降级: %s" % exc)
            return

        # 没起服务不自动启动：给一个真能点的按钮，点了再走启动 + 重试
        from framework.api_service import api_alive
        if not api_alive():
            self._set_web_note(
                "本地网页台还没启动。点下面的按钮在后台起服务，"
                "或者先在命令行运行 python main.py --api。")
            self._web_start_btn.show()
            return

        self._web_ready = True
        from PyQt5.QtCore import QUrl
        try:
            view = QWebEngineView(self._web_host)
            view.setObjectName("webView")
            view.urlChanged.connect(self._on_web_url_changed)
            self._web_fallback.hide()
            self._web_host.layout().addWidget(view)
            self._wire_web_channel(view)
            view.setUrl(QUrl(self._web_base + "/"))
        except Exception as exc:      # noqa: BLE001
            # 这个函数是页面切换信号里调的，槽里的未捕获异常会被 PyQt 直接
            # abort 掉整个进程（授权卡那条踩过一次，同样的坑不踩第二次）。
            logger.warning("[Workspace] 内嵌浏览器创建失败: %s" % exc)
            self._set_web_note(
                "内嵌浏览器创建失败：%s\n可以先用浏览器打开 %s/ 。"
                % (exc, self._web_base))
            return
        self._web_view = view
        self._web_timer.stop()
        self._web_placeholder.hide()
        self._notify("网页台已内嵌：与浏览器访问的是同一份网页")

    def _wire_web_channel(self, view):
        """给内嵌网页挂 QWebChannel，让「读本机文件」弹 Qt 原生选择框。

        失败（没装 QtWebChannel 之类）不算错：网页端会自动退回「手动填
        完整路径」的旧入口，不影响其它能力。
        """
        try:
            from PyQt5.QtWebChannel import QWebChannel
            channel = QWebChannel(view.page())
            channel.registerObject("filePicker", _FilePickerBridge(self))
            view.page().setWebChannel(channel)
        except Exception as exc:      # noqa: BLE001
            logger.debug("[Workspace] 网页文件选择桥不可用: %s" % exc)

    def _on_web_url_changed(self, _url=None):
        """网页每次导航后把当前主题带过去，避免工作台深色/网页浅色打架。"""
        self._sync_web_theme()

    def _sync_web_theme(self):
        view = getattr(self, "_web_view", None)
        if view is None:
            return
        try:
            # QtWebEngine 里 dataset.xxx 赋值不可靠，用 setAttribute 直写
            view.page().runJavaScript(
                "document.documentElement.setAttribute('data-theme','%s');"
                % self._theme)
        except Exception as e:      # noqa: BLE001 页面还没加载完不算错
            logger.debug("[Workspace] 网页主题同步跳过: %s" % e)

    def _refresh_web(self):
        """每次切到网页台都走这里：先懒加载，再刷新状态提示。"""
        self._try_init_web_view()
        if self._web_view is not None:
            self._set_web_note("")
            self._web_start_btn.hide()
            self._sync_web_theme()
        elif not self._web_placeholder.text():
            self._set_web_note(
                "正在准备网页台……若长时间没反应，点「刷新本页」重试。")

    def _set_web_note(self, text: str):
        """网页台降级说明：文案长度会变，每次写完重新量一次高度。"""
        self._web_placeholder.setText(text)
        self._fit_wrapped(self._web_placeholder, 460)

    # ---------------- 页面：关于 ----------------
    def _build_about_page(self, hint):
        """关于页只说三件事：能力默认全开、数据在哪、怎么用。

        以前这里先是六行能力开关，后面跟着一屏操作说明——用户打开「关于」
        想看的是版本与数据，不是一份需要逐条读的说明书。开关已全部默认
        开启（见 framework/config.py），说明也收进「查看完整使用说明」。
        """
        page, v = self._page_shell(hint)
        scroll = QScrollArea()
        scroll.setObjectName("aboutScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, theme.SP["s"], 0)
        bv.setSpacing(theme.SP["m"])

        card, cv = self._card(
            "凌零 %s" % VERSION,
            "桌面 AI 数字员工：直接说一句就能办公、改文档、查资料、记事；"
            "能力全部默认开启，不需要先来这里打开任何开关。")
        for line in (
            "左侧五个页签切换页面：对话 / 自我进化 / 我的技能 / 我的交付 / 关于与设置",
            "所有按钮点完都会在窗口底部留一句结果（绿色=成功，红色=没做成）",
            "对话页顶部可以新建 / 切换 / 删除对话，多开几路互不干扰",
        ):
            lab = QLabel("·  " + line)
            lab.setObjectName("cardDesc")
            lab.setWordWrap(True)
            cv.addWidget(lab)
        cv.addWidget(self._button_row(
            self._ghost("打开设置窗口", self._open_settings, "settings"),
            self._ghost("查看完整使用说明", self._show_help, "about")))
        bv.addWidget(card)

        card, cv = self._card("执行轨迹（工程面板）",
                              "每轮的事件、动作、失败与状态哈希链，排障时才会用到，"
                              "所以没有放进左侧导航。")
        self._trace_summary_label = QLabel("")
        self._trace_summary_label.setObjectName("cardDesc")
        self._trace_summary_label.setWordWrap(True)
        cv.addWidget(self._trace_summary_label)
        cv.addWidget(self._button_row(
            self._ghost("打开执行轨迹",
                        lambda: self.switch_page(page_index("trace")),
                        "trace")))
        bv.addWidget(card)

        # 数据位置与本机访问合成一张卡：两件事都在回答「我的东西在哪」
        card, cv = self._card(
            "数据与隐私",
            "轨迹、记忆与本机访问授权都记在这台电脑上，不含对话原文；"
            "读桌面 / 文档 / 下载以外的文件前会先弹授权卡，重启自动失效。")
        self._data_dir_label = QLabel("")
        self._data_dir_label.setObjectName("cardDesc")
        self._data_dir_label.setProperty("role", "mono")
        self._data_dir_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._data_dir_label.setWordWrap(True)
        cv.addWidget(self._data_dir_label)
        self._grant_note = QLabel("")
        self._grant_note.setObjectName("cardDesc")
        self._grant_note.setWordWrap(True)
        cv.addWidget(self._grant_note)
        cv.addWidget(self._button_row(
            self._ghost("撤销全部本机访问", self._revoke_all_grants, "shield")))
        bv.addWidget(card)

        bv.addStretch(1)
        scroll.setWidget(body)
        v.addWidget(scroll, 1)
        self._refresh_about()
        return page, self._refresh_about

    def help_text(self) -> str:
        """完整使用说明：只在对话框里展示，不再占满整页当文字墙。"""
        rows = "\n".join("  " + line for line in OPERATION_ROWS)
        return (
            "凌零 · 桌面 AI 数字员工 %s\n\n"
            "这个窗口能点的地方：左侧五个页签、顶栏带文字按钮、"
            "底部输入框（回车发送）。"
            "每个页面顶部写了一句「这页是干嘛的」，"
            "每个按钮点完都会在右下角状态栏留一句结果（绿色=成功，红色=没做成）。\n\n"
            "左侧导航\n"
            "  对话：看聊天记录，底部输入框回车发送\n"
            "  自我进化：凌零记住的一切——事实、你的喜好、它踩过并改正的坑，"
            "合成一张记忆列表，可筛选可搜索；「导出记忆…」存成一个文件，"
            "换电脑后「导入记忆…」即继承\n"
            "  我的技能：从文件/文件夹归纳的可重放流程，可重放、可删除\n"
            "  我的交付：双击或点「打开选中文件」打开生成过的文档\n"
            "  关于与设置：版本与要点、执行轨迹入口、数据位置与隐私\n"
            "  执行轨迹不在导航里：它是工程面板（事件 / 动作 / 失败 / 状态哈希链），"
            "从「关于与设置」里点「打开执行轨迹」进，那一页能生成并打开时间线网页\n\n"
            "按钮都做什么\n%s\n\n"
            "清空 / 删除类操作会先弹确认框，取消也会给提示\n\n"
            "没有的功能（所以界面上也没有按钮）\n"
            "  文件引用前缀、分支选择、访问级别、模型下拉、语音按钮："
            "本项目没有对应能力，不放空壳控件\n"
            "  撤销 / 待办 / 提醒 / 工作流 / 工作日志：由凌零按需自动处理，"
            "界面上不再单列手动入口\n\n"
            "隐私\n"
            "  聊天记录只写在本机数据目录；仓库里不含你的对话内容，"
            "data/ 已在 .gitignore 中。\n"
            % (VERSION, rows))

    def _show_help(self):
        box = QMessageBox(self)
        box.setWindowTitle("使用说明")
        box.setTextFormat(Qt.PlainText)
        box.setText(self.help_text())
        box.setStandardButtons(QMessageBox.Ok)
        box.exec_()
        self._notify("已显示使用说明")

    def _open_settings(self):
        self._emit_or_notify(
            self.settings_requested, "已请求打开设置窗口",
            "设置窗口没有接线：请从桌宠右键菜单或托盘「显示设置」打开")

    def _grant_entries(self) -> list:
        """本次会话已放开的路径（判据在 grant_service，这里只读展示）。"""
        try:
            return list((self.fw.grant_state() or {}).get("grants") or [])
        except Exception:      # noqa: BLE001 老版本 Framework 可能没有这个方法
            return []

    def _revoke_all_grants(self):
        """撤销后判据只看空的授权记录：同一路径必须重新弹卡。"""
        try:
            cleared = int(self.fw.revoke_grants() or 0)
        except Exception as e:      # noqa: BLE001
            self._notify("撤销失败：%s" % e, ok=False)
            return
        self._refresh_page_if_built("about")
        self._refresh_status()
        self._notify("已撤销 %d 条本机访问授权；再读同一路径会重新弹卡" % cleared)

    def _refresh_about(self):
        if not hasattr(self, "_data_dir_label"):
            return      # 页面还没建（懒加载），切过去时 refresh_current 会刷
        try:
            self._data_dir_label.setText(app_data_dir())
        except Exception:      # noqa: BLE001 路径拿不到不影响本页其余内容
            self._data_dir_label.setText("（数据目录读取失败）")
        # 轨迹摘要放在这里说人话：不打开那一页也知道有没有东西可看
        try:
            traj = getattr(self.fw, "trajectory", None)
            if traj is None:
                self._trace_summary_label.setText("轨迹子系统当前不可用。")
            else:
                s = traj.summarize()
                self._trace_summary_label.setText(
                    "本机已记录 %d 轮 / %d 个事件，失败率 %.1f%%。"
                    % (s["turns"], s["events"], s["failure_rate"] * 100)
                    if s["turns"] else "还没有记录：发一句指令就会产生第一轮。")
        except Exception as e:      # noqa: BLE001 摘要读不到不影响路径与授权
            logger.warning(f"[Workspace] 轨迹摘要读取失败: {e}")
            self._trace_summary_label.setText("轨迹摘要暂时读不到，点进去看即可。")
        grants = self._grant_entries()
        self._grant_note.setText(
            "当前没有额外放开的路径。" if not grants else
            "本次会话放开了 %d 条路径（重启后自动失效）。" % len(grants))

    # ------------------------------------------------------------
    # 交互与状态
    # ------------------------------------------------------------
    def _set_empty_hint(self, table, count, hint):
        if count == 0 and hasattr(table, "setRowCount"):
            table.setRowCount(1)
            for col in range(table.columnCount()):
                table.setItem(0, col, _cell(hint if col == 0 else ""))

    def _connect_framework(self):
        # 用信号而不是 register_callback：后者是单值表，会覆盖桌宠的气泡回调
        try:
            self.fw.history_changed.connect(self._on_history_changed)
        except Exception as e:      # noqa: BLE001
            logger.warning(f"[Workspace] 对话信号连接失败: {e}")

    def _on_history_changed(self):
        """框架写进新消息时的入口。

        先把「正在思考」收掉（只改一行字，很便宜，看别的页时也不会留着
        一句过期的等待提示），再决定要不要重绘对话流：窗口收在托盘、或
        用户正在看别的页时不重绘——整表重建要 100ms 出头，而此刻它根本
        不在屏幕上，只会白白卡住正在回复的桌宠。回到对话页/重新打开
        工作台时 refresh_current 会照常刷新。
        """
        history = list(getattr(self.fw.memory, "history", []) or [])
        if self._awaiting_reply and history and \
                history[-1].get("role") == "assistant":
            self._awaiting_reply = False
            self._sync_send_button()      # 回复到了：换回发送箭头
            self._hide_thinking()
            feedback = getattr(self, "_feedback", None)
            if feedback is not None:
                feedback.clear()
        if not self.isVisible() or \
                PAGE_DEFS[self._stack.currentIndex()][0] != "chat":
            return
        self._refresh_chat()

    def detach(self):
        """测试/销毁前断开信号，避免多个窗口实例重复刷新。"""
        try:
            self.fw.history_changed.disconnect(self._on_history_changed)
        except (TypeError, RuntimeError):
            pass
        self._status_timer.stop()
        self._feedback_timer.stop()
        self._refit_timer.stop()
        self._stop_prewarm()
        # 网页台的重试链也得停：窗口都关了还在等「服务起来没有」没有意义，
        # 回调打在一个已 hide/待销毁的窗口上只会出事。
        self._web_timer.stop()
        self._autostart_timer.stop()

    def _ensure_page(self, key: str) -> bool:
        """按需构建某一页；已建过就直接返回 True。

        占位控件先占住栈下标，页面建好后就地替换：insertWidget 到原下标后
        旧占位自动后移一位，再移除它，于是 PAGE_DEFS 的下标永远对得上。
        """
        if self._page_refresh.get(key):
            return True
        idx = page_index(key)
        if idx < 0 or idx >= len(PAGE_DEFS) or PAGE_DEFS[idx][0] != key:
            return False
        try:
            widget, refresh = getattr(self, "_build_%s_page" % key)(
                PAGE_DEFS[idx][2])
        except Exception as e:      # noqa: BLE001 单页构建失败不该拖垮整个窗口
            logger.warning(f"[Workspace] 构建 {key} 页失败: {e}")
            self._page_refresh[key] = lambda: None
            return False
        old = self._stack.widget(idx)
        self._stack.insertWidget(idx, widget)
        if old is not None:
            self._stack.removeWidget(old)
            old.deleteLater()
        self._page_widgets[key] = widget
        self._page_refresh[key] = refresh
        return True

    def _start_prewarm(self):
        """首次打开后按空闲节奏把其余页建好，用户真切页时已经在，不会顿一下。"""
        if getattr(self, "_prewarm_timer", None) is None:
            self._prewarm_timer = QTimer(self)
            self._prewarm_timer.setInterval(120)
            self._prewarm_timer.timeout.connect(self._prewarm_step)
        if any(self._page_refresh.get(k) is None for k, _t, _h in PAGE_DEFS):
            self._prewarm_timer.start()

    def _prewarm_step(self):
        """一次只建一页：单页构建耗时几十到一百多毫秒，摊在空闲里才不卡。"""
        for key, _title, _hint in PAGE_DEFS:
            if self._page_refresh.get(key) is None:
                self._ensure_page(key)
                return
        timer = getattr(self, "_prewarm_timer", None)
        if timer is not None:
            timer.stop()

    def switch_page(self, index: int):
        index = max(0, min(index, len(PAGE_DEFS) - 1))
        # 页面是按需构建的：切过去之前先把它建出来，否则显示的是空占位
        self._ensure_page(PAGE_DEFS[index][0])
        self._stack.setCurrentIndex(index)
        btn = self._nav_buttons[index]
        if btn is not None:
            btn.setChecked(True)
        else:
            # 隐藏页没有自己的按钮：整组取消选中，否则顶栏写着「执行轨迹」，
            # 左边却还亮着上一次那一项。互斥组要先关掉互斥才能全不选。
            self._nav_group.setExclusive(False)
            for b in self._nav_buttons:
                if b is not None:
                    b.setChecked(False)
            self._nav_group.setExclusive(True)
        # 投影跟着选中态走：只有当前页那一项浮起来（必须放在 if/else 之后，
        # 否则会被 for...else 的语义吃掉，导致每次切页把选中态全清空）
        for i, nav_btn in enumerate(self._nav_buttons):
            lift = getattr(self, "_nav_lifts", {}).get(i)
            if lift is not None and nav_btn is not None:
                lift.set_active(i == index)
        self._title.setText(PAGE_DEFS[index][1])
        self._page_hint.setText(PAGE_DEFS[index][2])
        # 内置网页现在是对话页里的一块，命令栏在整页底部常驻：
        # 可以一边看网页一边在命令栏里下指令，不用为了打字先把它收起来。
        self._cmd_bar.setVisible(True)
        self.refresh_current()

    def refresh_current(self):
        key = PAGE_DEFS[self._stack.currentIndex()][0]
        self._ensure_page(key)
        try:
            self._page_refresh[key]()
        except Exception as e:      # noqa: BLE001 单个页面异常不拖垮整个窗口
            logger.warning(f"[Workspace] 刷新 {key} 页失败: {e}")
        # 内置网页展开着就一起刷新，否则切回来看到的还是上一次的页面状态
        if key == "chat" and getattr(self, "_web_open", False):
            try:
                self._refresh_web()
            except Exception as e:      # noqa: BLE001
                logger.warning(f"[Workspace] 刷新内置网页失败: {e}")
        self._refresh_status()

    def _refresh_status(self):
        traj = getattr(self.fw, "trajectory", None)
        prefs = getattr(self.fw, "prefs", None)
        rules = getattr(self.fw, "rules", None)
        s = traj.summarize() if traj is not None else {
            "turns": 0, "events": 0, "failure_rate": 0.0, "tokens": 0,
            "chain_ok": True}
        n_prefs = len(prefs.all()) if prefs is not None else 0
        n_rules = len([r for r in rules.all() if r.get("enabled")]) \
            if rules is not None else 0
        n_facts = len(getattr(getattr(self.fw, "memory", None), "facts", []) or [])
        n_todos = len(getattr(getattr(self.fw, "tasks", None), "todos", []) or [])
        n_deliv = len(getattr(getattr(self.fw, "tasks", None), "deliveries", []) or [])

        fail = s["failure_rate"] * 100
        # 底部不再常驻这些数字（见 _build_status）；这份摘要挂在导航「本机数据」
        # 的悬浮提示上，鼠标停一下就能看到全部读数。
        values = {
            "turns": "轮次 %d" % s["turns"],
            "events": "事件 %d" % s["events"],
            "fail": "失败率 %.1f%%" % fail,
            "tokens": "token %d" % s["tokens"],
            "prefs": "偏好 %d" % n_prefs,
            "rules": "生效规则 %d" % n_rules,
            "chain": "哈希链 %s" % ("完整" if s["chain_ok"] else "断开"),
        }
        ai = (self.fw.ai_status_text()
              if hasattr(self.fw, "ai_status_text") else "")
        self._status_full = "  ·  ".join(
            [values[key] for key, _label in self._SUMMARY_FIELDS]
            + ([ai] if ai else []))

        self._nav_groups.setText(
            "任务：待办 %d 项\n交付：已生成 %d 份\n自我进化：记忆 %d 条 · 偏好 %d 条"
            " · 生效规则 %d 条" % (n_todos, n_deliv, n_facts, n_prefs, n_rules))
        self._nav_groups.setToolTip(self._status_full)

    def toggle_theme(self):
        self._apply_theme("dark" if self._theme == "light" else "light")
        self._refresh_chat()
        self._refresh_page_if_built("about")
        self.save_state()
        self._notify("已切换到%s主题（工作台与桌宠同步换肤）" %
                     ("浅色" if self._theme == "light" else "深色"))

    def _apply_theme(self, name: str):
        """主题只有一个来源：ui/theme.py。这里只记下选择并触发全局换肤。"""
        self._theme = theme.set_theme(
            name if name in ("light", "dark") else "dark")
        # 字体/内边距都变了：旧气泡的尺寸不再有效，对话流必须整表重建
        self._msg_entries = []
        self._refit_width = 0
        self._recolor_icons()
        self._sync_web_theme()      # 工作台换肤时内嵌网页台一起换
        _polish_native_frame(self)  # 深/浅切换时同步系统标题栏与边框
        if hasattr(self, "_theme_btn"):
            self._theme_icon_name = "moon" if self._theme == "dark" else "sun"
            self._theme_btn.setIcon(
                icon(self._theme_icon_name, theme.T("TEXT2", self._theme), 15))
            self._icon_buttons[self._theme_btn] = (
                self._theme_icon_name, "muted")

    def _recolor_icons(self):
        """矢量图标不吃 QSS，主题切换后要按新的令牌色重画一遍。"""
        text_color, nav_color = _icon_palette(self._theme)
        muted = theme.T("TEXT2", self._theme)
        accent = theme.T("ACCENT_TEXT", self._theme)
        for btn, (name, kind) in list(self._icon_buttons.items()):
            color = {"nav": nav_color, "accent": accent, "muted": muted,
                     "white": accent,
                     "ink": theme.T("INK_TEXT", self._theme),
                     "brand": theme.T("ACCENT", self._theme)}.get(kind, text_color)
            btn.setIcon(icon(name, color, btn.iconSize().width() or 16))
        tile = getattr(self, "_brand_tile", None)
        if tile is not None:
            tile.setPixmap(icon("sparkle", theme.T("ACCENT", self._theme), 18)
                           .pixmap(18, 18))

    def _apply_maximize(self, on: bool):
        self._max_state = bool(on)
        if on:
            self.showMaximized()
        else:
            self.showNormal()
        self._maximize_btn.setText("  还原" if on else "  最大化")

    def toggle_maximize(self):
        self._apply_maximize(not self._max_state)
        self.save_state()
        self._notify("窗口已%s" % ("最大化" if self._max_state else "还原"))

    def prewarm_display(self):
        """趁程序空闲把窗口真正建出来一次（屏幕外），首次点开只剩 show()。

        Qt 第一次 show 一个这么重的窗口要 ~200ms：创建原生窗口、整棵树首次
        布局与首帧绘制。用 WA_DontShowOnScreen 让它「已实现但不显示」地跑完
        这一遍，用户真点开时只需把已就绪的窗口搬上屏（实测 209ms → 30ms）。
        """
        if getattr(self, "_display_prewarmed", False) or self.isVisible():
            return
        self._display_prewarmed = True
        self.setAttribute(Qt.WA_DontShowOnScreen, True)
        try:
            self.show()
            QApplication.processEvents()
        finally:
            self.hide()
            self.setAttribute(Qt.WA_DontShowOnScreen, False)

    def open_workspace(self):
        """从桌宠/托点开：首次按记住的偏好自动最大化。"""
        self.show()
        if self._first_open:
            self._first_open = False
            self._apply_maximize(self._maximized_pref)
        self.raise_()
        self.activateWindow()
        self.refresh_current()
        # 窗口已经在屏幕上、用户还在看当前页：趁这段空闲把其余页建好，
        # 之后切页就是纯切换，不会有构建时的那一下停顿。
        self._start_prewarm()
        # 首次显示之后视口宽度才真正确定，气泡按真实宽度重排一次
        # （窗口还没显示时构建的那批气泡量的是默认视口宽）
        self._refit_width = 0
        self._refit_bubbles()

    def hide_to_pet(self):
        self.save_state()
        self._stop_prewarm()
        self.hide()
        self.workspace_closed.emit()

    def _stop_prewarm(self):
        timer = getattr(self, "_prewarm_timer", None)
        if timer is not None:
            timer.stop()

    def _restore_state(self):
        try:
            w = int(self._settings.value("width", 1180))
            h = int(self._settings.value("height", 780))
            self.resize(max(960, w), max(600, h))
        except (TypeError, ValueError):
            pass
        self._maximized_pref = str(
            self._settings.value("maximized", "true")).lower() == "true"

    def save_state(self):
        self._settings.setValue("width", self.width())
        self._settings.setValue("height", self.height())
        self._settings.setValue("maximized",
                                "true" if self._max_state else "false")
        self._settings.setValue("theme", self._theme)
        self._settings.sync()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide_to_pet()
            return
        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        """命令栏三件事：焦点环、Ctrl+V 粘贴文件或图片、拖文件进来。

        只拦「剪贴板 / 拖放里确实有本机文件或一张图」的情况，其余一律交给
        默认处理——否则普通文字粘贴会被吞掉，比原来的问题更糟。
        """
        chat_input = getattr(self, "_chat_input", None)
        composer = getattr(self, "_composer", None)
        if obj is chat_input:
            if event.type() == QEvent.FocusIn:
                self._composer.setProperty("focused", "true")
                _repolish(self._composer)
            elif event.type() == QEvent.FocusOut:
                self._composer.setProperty("focused", "false")
                _repolish(self._composer)
            elif event.type() == QEvent.KeyPress and event.matches(QKeySequence.Paste):
                # 文件 / 图片进附件区；剪贴板里只是文字就不拦，交给默认粘贴
                if self._paste_clipboard():
                    return True
        if obj is chat_input or obj is composer:
            kind = event.type()
            if kind in (QEvent.DragEnter, QEvent.DragMove):
                if self._local_paths_from_mime(event.mimeData()):
                    event.setDropAction(Qt.CopyAction)
                    event.acceptProposedAction()
                    self._set_drop_hint(True)
                    return True
            elif kind == QEvent.DragLeave:
                self._set_drop_hint(False)
            elif kind == QEvent.Drop:
                self._set_drop_hint(False)
                paths = self._local_paths_from_mime(event.mimeData())
                if paths:
                    event.setDropAction(Qt.CopyAction)
                    event.acceptProposedAction()
                    self._attach_paths(paths)
                    return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event):
        # 关闭窗口 ≠ 退出程序：保存状态后隐藏，桌宠与托盘继续常驻
        self.save_state()
        self._stop_prewarm()
        self.hide()
        self.workspace_closed.emit()
        event.ignore()
