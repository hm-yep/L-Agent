# -*- coding: utf-8 -*-
"""UI 管理器：对话气泡 + 信息卡片 + 设置窗口 + 系统托盘

- BubbleWidget:   漫画风格气泡（白色圆角 + 小三角尾巴，自动淡出）
- InfoCardWidget: 搜索结果卡片（名称/路径/大小，可手动关闭或自动关闭）
- SettingsDialog: 性格切换 / 开机自启 / 主动互动开关 / 退出
- TrayIcon:       托盘图标（右键退出）
"""

from PyQt5.QtCore import (
    Qt, QEvent, QRect, QSize, QTimer, QPropertyAnimation, pyqtSignal,
)
from PyQt5.QtGui import QColor, QFont, QPainter, QPixmap, QPainterPath, QTextDocument
from PyQt5.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout, QPushButton, QComboBox,
    QCheckBox, QSystemTrayIcon, QMenu, QAction, QGraphicsOpacityEffect,
    QGraphicsDropShadowEffect, QApplication, QLineEdit,
    QScrollArea, QFrame, QLayout, QListWidget, QListWidgetItem, QStackedWidget,
)

from framework import config
from framework.utils import plain_text, resource_path, logger
from . import theme
from .icons import icon, icon_label, pixmap


# ============================================================
# 漫画对话气泡
# ============================================================
class BubbleWidget(QWidget):
    """角色头顶的漫画气泡：显示 3~4 秒后自动淡出"""

    MAX_TEXT_WIDTH = theme.DIM["float_bubble_text_w"]   # 文本区最大宽度（超宽自动换行）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        panel = QWidget(self)
        panel.setObjectName("bubblePanel")
        panel_layout = QVBoxLayout(panel)
        m = theme.SP
        panel_layout.setContentsMargins(m["xl"], m["m"], m["xl"], m["m"])
        self._label = QLabel(panel)
        self._label.setObjectName("bubbleLabel")
        self._label.setWordWrap(True)
        panel_layout.addWidget(self._label)

        tail_h = self._tail_h = m["m"]   # 底部三角尾巴高度
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, tail_h)
        outer.addWidget(panel)

        # 淡出动画
        self._opacity = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._opacity)
        self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade.setDuration(600)

        # 自动消失定时器
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)

        # 手动算尺寸时需要的边距：直接从上面两个布局读，避免两处数字各写一遍
        pm = panel_layout.contentsMargins()
        self._pad_lr = pm.left() + pm.right()
        self._pad_tb = pm.top() + pm.bottom() + tail_h
        # 样式由 ui/theme.py 装到 QApplication 上统一生效，这里不再单独加载

    # ------------------------------------------------------------
    def show_text(self, text: str, pet_x: int, pet_y: int):
        """显示气泡文本，锚定在角色头顶"""
        text = plain_text(text)
        self._label.setText(text)
        self._resize_for_text(text)
        self._place_above(pet_x, pet_y)
        self._opacity.setOpacity(1.0)
        self.show()
        self.raise_()
        self._hide_timer.start(self._duration_for(text))

    @staticmethod
    def _duration_for(text: str) -> int:
        """按字数决定停留时长：基础 3.5 秒 + 每字 180ms，封顶 30 秒，
        让用户来得及看完长回复而不用去翻聊天记录"""
        chars = sum(1 for c in text if not c.isspace())
        return min(config.BUBBLE_DURATION + chars * config.BUBBLE_MS_PER_CHAR,
                   config.BUBBLE_DURATION_MAX)

    def _resize_for_text(self, text: str):
        """按文本实际换行结果手动计算气泡宽高。

        Qt 的 wordWrap + adjustSize 有布局缺陷：多行长文本会被压成
        "窄高条"。这里用字体度量先算出换行后的真实宽高，再定死尺寸。
        """
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)   # 解除上一条的 fixed 限制
        self._label.setMinimumSize(0, 0)
        self._label.setMaximumSize(16777215, 16777215)

        self._label.ensurePolished()              # 让 QSS 字体先生效
        fm = self._label.fontMetrics()
        lines = text.split("\n")
        natural = max((fm.horizontalAdvance(ln) for ln in lines),
                      default=0)
        if natural <= self.MAX_TEXT_WIDTH:
            # 短文本：不换行，一行一行排
            w = max(natural, 24)
        else:
            # 长文本：限宽换行，宽度取换行后最宽那一行
            rect = fm.boundingRect(0, 0, self.MAX_TEXT_WIDTH, 1000000,
                                   Qt.TextWordWrap, text)
            w = rect.width()
        # 高度改用 QTextDocument 精确测量：boundingRect / fm.height 对多行
        # 文本少算行间距，长回复最后几行会被气泡底边拦腰截断。
        doc = QTextDocument()
        doc.setDefaultFont(self._label.font())
        doc.setDocumentMargin(0)
        doc.setTextWidth(max(1, w))
        doc.setPlainText(text)
        h = int(doc.size().height())
        # 2px 冗余防边缘裁切；手动定死窗口尺寸——不能走 adjustSize()，
        # 它读到的是布局缓存的旧 sizeHint（布局失效事件要等事件循环），
        # 会导致气泡尺寸滞后一轮、长文本被压成上一条的形状
        self._label.setFixedSize(w + 2, h + 2)
        self.setFixedSize(w + 2 + self._pad_lr, h + 2 + self._pad_tb)

    def follow(self, pet_x: int, pet_y: int):
        """角色移动时跟随"""
        if self.isVisible():
            self._place_above(pet_x, pet_y)

    def _place_above(self, pet_x: int, pet_y: int):
        """放置在角色头顶（超出屏幕右边界时自动内收）"""
        screen = QApplication.primaryScreen().availableGeometry()
        x = pet_x + config.PET_SIZE // 2 - self.width() // 2
        x = max(screen.left() + 4, min(x, screen.right() - self.width() - 4))
        y = pet_y - self.height() - 6
        if y < screen.top():
            y = pet_y + config.PET_SIZE + 6
        self.move(x, y)

    def _fade_out(self):
        """淡出后隐藏"""
        self._fade.stop()
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        try:
            self._fade.finished.disconnect()
        except TypeError:
            pass
        self._fade.finished.connect(self.hide)
        self._fade.start()

    def paintEvent(self, event):
        """绘制指向角色的三角尾巴：填浮层底色，只描两条斜边，不压住面板上沿"""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        base, half = h - self._tail_h, 10
        left, right, tip = (w / 2 - half, base), (w / 2 + half, base), (w / 2, h - 1)
        fill = QPainterPath()
        fill.moveTo(*left)
        fill.lineTo(*tip)
        fill.lineTo(*right)
        fill.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.Q("FLOAT_BG"))
        painter.drawPath(fill)
        edge = QPainterPath()
        edge.moveTo(*left)
        edge.lineTo(*tip)
        edge.lineTo(*right)
        painter.setPen(theme.Q("FLOAT_BORDER"))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(edge)


# ============================================================
# 信息卡片
# ============================================================
class InfoCardWidget(QWidget):
    """搜索结果信息卡片：应用名称 + 完整路径 + 文件大小 + 关闭按钮"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        panel = QWidget(self)
        panel.setObjectName("cardPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(theme.SP["l"], theme.SP["m"],
                                  theme.SP["m"], theme.SP["m"])
        layout.setSpacing(theme.SP["s"])

        # 标题行：矢量图标 + 名称 + 关闭按钮
        top = QHBoxLayout()
        self._icon = QLabel(panel)
        self._icon.setObjectName("cardIcon")
        self._icon.setFixedSize(20, 20)
        top.addWidget(self._icon)
        top.addSpacing(theme.SP["xs"] if "xs" in theme.SP else 6)
        self._title = QLabel(panel)
        self._title.setObjectName("cardTitleFloat")
        top.addWidget(self._title)
        top.addStretch()
        close_btn = QPushButton("×", panel)
        close_btn.setObjectName("cardClose")
        close_btn.setFixedSize(24, 24)
        close_btn.clicked.connect(self.close)
        top.addWidget(close_btn)
        layout.addLayout(top)
        self._top = top

        # 路径 + 大小
        self._path = QLabel(panel)
        self._path.setObjectName("cardPath")
        self._path.setWordWrap(True)
        self._path.setMaximumWidth(theme.DIM["card_path_w"])
        layout.addWidget(self._path)

        self._size = QLabel(panel)
        self._size.setObjectName("cardSize")
        layout.addWidget(self._size)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(theme.SP["m"], theme.SP["m"],
                                 theme.SP["m"], theme.SP["m"])
        outer.addWidget(panel)
        # 横向 chrome = 外层留白 + 面板留白；从布局读回，改令牌不会算错
        _o_l, _, _o_r, _ = outer.getContentsMargins()
        _p_l, _, _p_r, _ = layout.getContentsMargins()
        self._chrome_w = _o_l + _o_r + _p_l + _p_r

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(22)
        shadow.setOffset(0, 4)
        shadow.setColor(theme.Q("SHADOW"))
        panel.setGraphicsEffect(shadow)

        # 自动关闭（5~8 秒）
        self._auto_timer = QTimer(self)
        self._auto_timer.setSingleShot(True)
        self._auto_timer.timeout.connect(self.close)

    # ------------------------------------------------------------
    def show_card(self, title: str, path: str = "", size: str = "",
                  near_x: int = None, near_y: int = None, icon: str = ""):
        """展示卡片：出现在屏幕右下角或角色旁边（icon 为矢量线框图标名）"""
        self._title.setText(title)
        if icon:
            self._icon.setPixmap(pixmap(icon, theme.T("ACCENT"), 20))
            self._icon.setVisible(True)
        else:
            self._icon.setVisible(False)
        self._path.setText(path or "—")
        self._size.setText(size or "")
        self._resize_path(self._path.text())

        screen = QApplication.primaryScreen().availableGeometry()
        if near_x is not None:
            x = near_x + config.PET_SIZE + 20
            y = near_y
            if x + self.width() > screen.right():
                x = near_x - self.width() - 20
        else:
            x = screen.right() - self.width() - 30
            y = screen.bottom() - self.height() - 30
        self.move(max(screen.left(), x), max(screen.top(), y))

        self.show()
        self.raise_()
        self._auto_timer.start(config.CARD_DURATION)

    def _resize_path(self, path: str):
        """路径标签限宽换行手动算尺寸（避开 wordWrap+adjustSize 的压条缺陷）

        宽度还要单独保证容得下标题行：标题不换行，一旦卡片只按路径算宽，
        短路径 + 长文件名就会把标题压成一条缝（实测 157px 的字只剩 17px）。
        """
        max_w = theme.DIM["card_path_w"]
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self._path.setMinimumSize(0, 0)
        self._path.setMaximumSize(16777215, 16777215)
        self._path.ensurePolished()
        fm = self._path.fontMetrics()
        if fm.horizontalAdvance(path) <= max_w:
            self._path.setFixedSize(fm.horizontalAdvance(path) + 2,
                                    fm.height() + 2)
        else:
            rect = fm.boundingRect(0, 0, max_w, 1000000,
                                   Qt.TextWordWrap, path)
            self._path.setFixedSize(rect.width() + 2, rect.height() + 2)
        # 标题行需要的最小宽：让布局自己算（标题 + 两处行间距 + 关闭按钮），
        # 再补上横向留白。手工数间距会漏掉 stretch 两侧各一份。
        need_w = self._top.sizeHint().width() + self._chrome_w
        self.layout().activate()
        w = max(self._path.width() + self._chrome_w, need_w)
        self.setFixedSize(w, self.layout().sizeHint().height())


# ============================================================
# 设置窗口
# ============================================================
class SettingsDialog(QWidget):
    """设置窗口：性格切换 + 开机自启 + 主动互动 + 退出

    窗口尺寸由内容决定（不再写死 360x620），弹出时位置会夹紧到屏幕内，
    屏幕矮的时候内容可滚动——任何缩放比/分辨率下都不会有设置项看不到。
    """

    personality_changed = pyqtSignal(str)
    autostart_changed = pyqtSignal(bool)
    proactive_changed = pyqtSignal(bool)
    doc_changed = pyqtSignal(bool)                  # 允许凌零创建文件
    pexels_key_changed = pyqtSignal(str)            # 图库 Key（联网配图）
    vision_config_changed = pyqtSignal(str, str, str)   # 视觉key/url/model
    websearch_key_changed = pyqtSignal(str)         # 搜索 Key（联网调研）
    ai_config_changed = pyqtSignal(str, str, str)   # api_key, base_url, model
    reasoning_changed = pyqtSignal(str)             # 推理等级 auto/low/medium/high
    test_ai_requested = pyqtSignal(str, str, str)   # 测试连接
    lora_config_changed = pyqtSignal(bool, str, str, str)  # 开关,基座,适配器,设备
    test_lora_requested = pyqtSignal(str, str, str)        # 测试本地微调加载
    exit_requested = pyqtSignal()

    # 桌面端对话框尺寸：够宽才放得下左导航 + 右内容，够高才一屏看完一页
    DEFAULT_WIDTH = 900
    DEFAULT_HEIGHT = 620
    MIN_WIDTH = 720
    MIN_HEIGHT = 480
    SCREEN_MARGIN = 8            # 与屏幕边缘的最小间距
    NAV_W = 184                  # 左侧分类导航宽度
    NAV_ITEM_H = 34              # 导航项行高
    FIELD_LABEL_W = 72           # 两栏字段行里左侧标签的固定宽度

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("设置")
        self._drag_pos = None

        # 桌面端双栏：标题栏在上、页脚在下，中间左边分类导航、右边分页内容
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        shell = QWidget()
        shell.setObjectName("settingsShell")
        self._shell = shell
        outer.addWidget(shell)
        root = QVBoxLayout(shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- 标题栏（空白处可拖整窗）----
        header = QWidget()
        header.setObjectName("settingsHeader")
        self._header = header
        header.installEventFilter(self)
        head = QHBoxLayout(header)
        head.setContentsMargins(theme.SP["xl"], theme.SP["m"],
                                theme.SP["m"], theme.SP["m"])
        head.setSpacing(theme.SP["s"])
        head_text = QVBoxLayout()
        head_text.setContentsMargins(0, 0, 0, 0)
        head_text.setSpacing(0)
        title = QLabel("设置")
        title.setObjectName("settingsHeading")
        head_text.addWidget(title)
        # 副标题跟着左侧分类走，窗口标题区不再只是一句干巴巴的「设置」
        self._header_sub = QLabel("云端模型、本机推理与使用偏好")
        self._header_sub.setObjectName("settingsPageDesc")
        head_text.addWidget(self._header_sub)
        head.addLayout(head_text, 1)
        close_btn = QPushButton("×")
        close_btn.setObjectName("settingsClose")
        close_btn.setFixedSize(26, 26)
        close_btn.setToolTip("关闭设置（Esc）")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.close)
        head.addWidget(close_btn)
        root.addWidget(header)
        root.addWidget(self._rule())

        # ---- 左导航 + 右分页 ----
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)

        self._nav = QListWidget()
        self._nav.setObjectName("settingsNav")
        self._nav.setFixedWidth(self.NAV_W)
        self._nav.setFocusPolicy(Qt.NoFocus)         # 不用键盘导航，别抢焦点
        self._nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(self._nav)

        self._pages = QStackedWidget()
        self._pages.setObjectName("settingsPages")
        body.addWidget(self._pages, 1)

        # ---- 页 1：云端模型 ----
        v = self._add_page("robot", "云端模型",
                           "选一家、填上 Key 就能用；其余都收在「高级」里")

        # 进门先给一句话：现在用哪家、还差什么。不让用户在字段里猜。
        self._ai_hint = QLabel()
        self._ai_hint.setObjectName("settingsHint")
        self._ai_hint.setWordWrap(True)
        v.addWidget(self._ai_hint)

        # ① 选一家（地址与模型名自动带出来）
        self._provider = QComboBox()
        for name in config.provider_names():
            self._provider.addItem(config.PROVIDER_PRESETS[name]["label"], name)
        _idx = self._provider.findData(config.ACTIVE_PROVIDER)
        self._provider.setCurrentIndex(_idx if _idx >= 0 else 0)
        self._field(v, "选一家", self._provider,
                    "换一家不用记地址，下面会自动填好")

        # ② 填 Key（本机服务不需要，占位提示会写明）
        self._api_key = QLineEdit()
        self._api_key.setEchoMode(QLineEdit.Password)
        self._api_key.setPlaceholderText("sk-xxxxxxxxxxxxxxxx")
        self._api_key.setText(config.DEEPSEEK_API_KEY)
        self._eye = QPushButton("显示")
        self._eye.setObjectName("settingsAction")
        self._eye.setFixedWidth(52)
        self._eye.setCheckable(True)
        self._eye.toggled.connect(self._toggle_key_visible)
        self._api_key.textChanged.connect(self._update_ai_hint)
        key_row = QHBoxLayout()
        key_row.setSpacing(theme.SP["s"])
        key_row.addWidget(self._api_key, 1)
        key_row.addWidget(self._eye)
        self._field(v, "API Key", key_row)

        # ③ 高级：地址 / 模型 / 推理等级 / 备用档，默认收起。
        # 常用的只有上面两步，这些是「要调才点开」的，不占主界面。
        self._adv_btn = QPushButton("高级设置 ▾")
        self._adv_btn.setObjectName("settingsAction")
        self._adv_btn.setCheckable(True)
        self._adv_btn.setCursor(Qt.PointingHandCursor)
        self._adv_btn.toggled.connect(self._toggle_advanced)
        adv_row = QHBoxLayout()
        adv_row.setContentsMargins(self.FIELD_LABEL_W + theme.SP["m"], 0, 0, 0)
        adv_row.addWidget(self._adv_btn)
        adv_row.addStretch(1)
        v.addLayout(adv_row)

        self._adv = QWidget()
        adv = QVBoxLayout(self._adv)
        adv.setContentsMargins(0, 0, 0, 0)
        adv.setSpacing(theme.SP["s"])
        self._adv.setVisible(False)
        v.addWidget(self._adv)

        # 接口地址（选预设时自动填好，只有自定义才需要动）
        self._base_url = QLineEdit()
        self._base_url.setPlaceholderText("https://api.deepseek.com")
        self._base_url.setText(config.DEEPSEEK_BASE_URL)
        self._field(adv, "接口地址", self._base_url,
                    "选预设时会自动填；只有「自定义」才需要手改")

        # 模型选择（下拉 + 可手输自定义）
        self._model = QComboBox()
        self._model.setEditable(True)
        self._model.addItems(config.DEEPSEEK_MODELS)
        self._model.setCurrentText(config.DEEPSEEK_MODEL)
        self._model.currentTextChanged.connect(self._update_ai_hint)
        self._field(adv, "模型", self._model, "可手输其它 OpenAI 兼容模型名")

        # 推理等级：低/中/高会作为 reasoning_effort 发出去。官方 chat 模型
        # 会忽略它，支持该参数的聚合网关（硅基流动 / OpenRouter 等）会按它
        # 分配算力——所以标清「仅支持的模型生效」，不做成假开关。
        self._reasoning = QComboBox()
        for key, label in config.REASONING_EFFORTS:
            self._reasoning.addItem(label, key)
        idx = self._reasoning.findData(config.REASONING_EFFORT)
        self._reasoning.setCurrentIndex(idx if idx >= 0 else 0)
        self._field(adv, "推理等级", self._reasoning,
                    "仅支持该参数的模型 / 网关生效；官方 chat 会忽略")

        # 备用档（可选）：主档欠费/超时/Key 失效时自动换这家把话答完
        self._fallback = QComboBox()
        self._fallback.addItem("不启用（推荐先不填）", "")
        for name in config.provider_names():
            self._fallback.addItem(config.PROVIDER_PRESETS[name]["label"], name)
        _fb = self._fallback.findData(config.FALLBACK_PROVIDER)
        self._fallback.setCurrentIndex(_fb if _fb >= 0 else 0)
        self._field(adv, "备用档", self._fallback,
                    "可选：主模型不可用时自动换这家答完这一轮，不改你保存的选择")

        # 控件齐了再接信号：切接入方式时把那一档已存的值填进来
        self._provider.currentIndexChanged.connect(self._on_provider_changed)
        self._update_ai_hint()

        # 测试连接 + 状态
        self._test_btn = QPushButton("测试连接")
        self._test_btn.setObjectName("settingsAction")
        self._test_btn.clicked.connect(self._on_test)
        self._ai_status = QLabel("未配置")
        self._ai_status.setObjectName("aiStatus")
        self._ai_status.setWordWrap(True)
        v.addLayout(self._status_row(self._test_btn, self._ai_status))

        # ---- 页 2：本地微调（LoRA）----
        # 主链路的第一个 provider：开启后先问本地模型，答得不合协议才退云端。
        v = self._add_page(
            "sparkle", "本地微调",
            "选填：开启后先问本地模型，答得不合动作协议再退给云端")

        self._lora_enabled = QCheckBox("使用本地微调模型（没配 Key 也能真对话）")
        self._lora_enabled.setChecked(config.LORA_ENABLED)
        self._lora_enabled.setToolTip(
            "开启后对话先问本地微调模型；答得不合动作协议会退给云端模型")
        self._toggle(v, self._lora_enabled)

        self._lora_base = QLineEdit()
        self._lora_base.setPlaceholderText("Qwen/Qwen2.5-1.5B-Instruct")
        self._lora_base.setText(config.LORA_BASE_MODEL)
        self._field(v, "基座模型", self._lora_base)

        self._lora_adapter = QLineEdit()
        self._lora_adapter.setPlaceholderText("finetune/output")
        self._lora_adapter.setText(config.LORA_ADAPTER_PATH)
        self._field(v, "适配器", self._lora_adapter)

        self._lora_device = QComboBox()
        self._lora_device.addItems(["auto", "cpu", "cuda"])
        self._lora_device.setCurrentText(config.LORA_DEVICE)
        self._field(v, "设备", self._lora_device)

        self._lora_test_btn = QPushButton("测试加载")
        self._lora_test_btn.setObjectName("settingsAction")
        self._lora_test_btn.setToolTip("真的加载一次基座与适配器，看能不能用")
        self._lora_test_btn.clicked.connect(self._on_test_lora)
        self._lora_status = QLabel("已启用 · 未验证" if config.LORA_ENABLED
                                   else "未启用（对话走云端模型）")
        self._lora_status.setObjectName("aiStatus")
        self._lora_status.setWordWrap(True)
        v.addLayout(self._status_row(self._lora_test_btn, self._lora_status))

        # ---- 页 3：使用偏好 ----
        v = self._add_page("prefs", "使用偏好",
                           "性格、开机启动，以及凌零能动你电脑到什么程度")

        self._persona = QComboBox()
        self._persona.addItems(list(config.PERSONALITIES.keys()))
        self._persona.setCurrentText(config.DEFAULT_PERSONALITY)
        self._persona.currentTextChanged.connect(self.personality_changed.emit)
        self._field(v, "性格", self._persona)

        # 开机自启
        self._autostart = QCheckBox("开机自动启动")
        self._autostart.setChecked(config.AUTOSTART_ENABLED)
        self._autostart.toggled.connect(self.autostart_changed.emit)
        self._toggle(v, self._autostart)

        # 主动互动
        self._proactive = QCheckBox("无聊时主动搭话")
        self._proactive.setChecked(config.PROACTIVE_ENABLED)
        self._proactive.toggled.connect(self.proactive_changed.emit)
        self._toggle(v, self._proactive)

        # 文档生成（AI 调用本机工具创建 PPT / Word / Excel / PDF / HTML）
        self._doc = QCheckBox("允许凌零创建文件（PPT/Word/表格/PDF）")
        self._doc.setChecked(config.ALLOW_DOC_GENERATION)
        self._doc.toggled.connect(self.doc_changed.emit)
        self._toggle(v, self._doc)

        # ---- 页 4：外部服务 ----
        v = self._add_page(
            "globe", "外部服务",
            "按需填 Key：配图、看屏幕、联网调研分别对应不同的服务")

        # 图库 Key（Pexels，选填）：填了之后凌零做 PPT 会自动联网配图
        self._pexels = QLineEdit()
        self._pexels.setEchoMode(QLineEdit.Password)
        self._pexels.setPlaceholderText("Pexels API Key")
        self._pexels.setText(config.PEXELS_API_KEY)
        self._field(v, "图库 Key", self._pexels, "Pexels 图库，做 PPT 时自动配图")

        # 视觉模型（选填）：填了 Key 凌零就能"看"你的屏幕回答问题；
        # 默认智谱 glm-4.6v-flash，想换别的 OpenAI 兼容视觉模型再改下面两项
        self._vision = QLineEdit()
        self._vision.setEchoMode(QLineEdit.Password)
        self._vision.setPlaceholderText("智谱 Key")
        self._vision.setText(config.VISION_API_KEY)
        self._field(v, "视觉 Key", self._vision, "填了凌零能看懂你的屏幕")

        self._vision_url = QLineEdit()
        self._vision_url.setPlaceholderText("留空默认智谱地址")
        self._vision_url.setText(config.VISION_API_URL)
        self._field(v, "视觉地址", self._vision_url)

        self._vision_model = QLineEdit()
        self._vision_model.setPlaceholderText("留空默认 glm-4.6v-flash")
        self._vision_model.setText(config.VISION_MODEL)
        self._field(v, "视觉模型", self._vision_model)

        # 搜索 Key（选填）：填了凌零能联网调研，给报告/PPT 收集真实资料
        self._websearch = QLineEdit()
        self._websearch.setEchoMode(QLineEdit.Password)
        self._websearch.setPlaceholderText("智谱 Key")
        self._websearch.setText(config.WEBSEARCH_API_KEY)
        self._field(v, "搜索 Key", self._websearch, "填了能联网查资料、做调研")

        # 导航与分页接上：切换分类只换右半边，窗口尺寸不变
        self._nav.currentRowChanged.connect(self._on_page_changed)
        self._nav.setCurrentRow(0)

        # 页脚常驻在滚动区之外：保存 / 退出任何时候都看得见
        root.addWidget(self._rule())
        footer = QWidget()
        footer.setObjectName("settingsFooter")
        self._footer = footer
        foot_box = QHBoxLayout(footer)
        foot_box.setContentsMargins(theme.SP["xl"], theme.SP["m"],
                                    theme.SP["l"], theme.SP["m"])
        foot_box.setSpacing(theme.SP["s"])
        hint = QLabel("改动点保存后立即生效")
        hint.setObjectName("settingsHint")
        foot_box.addWidget(hint, 1)
        save = QPushButton("保存")
        save.setObjectName("settingsButton")
        save.clicked.connect(self._save)
        self._save_btn = save
        exit_btn = QPushButton("退出")
        exit_btn.setObjectName("exitButton")
        exit_btn.clicked.connect(self.exit_requested.emit)
        foot_box.addWidget(save)
        foot_box.addWidget(exit_btn)
        root.addWidget(footer)

    # ------------------------------------------------------------
    # 布局构件：分区卡片 + 两栏字段行（与工作台同一套卡片式排版）
    # ------------------------------------------------------------
    @staticmethod
    def _rule() -> QFrame:
        """一条 1px 分隔线（复用全局 #hline 样式）"""
        line = QFrame()
        line.setObjectName("hline")
        line.setFrameShape(QFrame.HLine)
        line.setFixedHeight(1)
        return line

    def _add_page(self, icon_name: str, title: str, desc: str) -> QVBoxLayout:
        """加一页设置：左边多一个分类项，右边多一张内容卡。

        返回卡片内的竖向布局，调用方往里塞字段行即可。窗口一次只显示一页，
        所以每页再各自套一层滚动区，屏幕矮的时候单页能滚，窗口本身不跳。
        """
        card = QWidget()
        card.setObjectName("settingsCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(theme.SP["l"], theme.SP["m"],
                             theme.SP["l"], theme.SP["m"])
        v.setSpacing(theme.SP["s"])

        page = QWidget()
        page.setObjectName("settingsPage")
        box = QVBoxLayout(page)
        box.setContentsMargins(theme.SP["xl"], theme.SP["l"],
                               theme.SP["xl"], theme.SP["l"])
        box.setSpacing(theme.SP["m"])
        d = QLabel(desc)
        d.setObjectName("settingsPageDesc")
        d.setWordWrap(True)
        box.addWidget(d)
        box.addWidget(card)
        box.addStretch(1)

        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setWidget(page)
        self._pages.addWidget(scroll)

        item = QListWidgetItem(icon(icon_name, theme.T("TEXT2"), 16), title)
        item.setSizeHint(QSize(0, self.NAV_ITEM_H))
        self._nav.addItem(item)
        return v

    def _on_page_changed(self, row: int):
        """切分类：只换右半边内容，窗口尺寸和页脚位置都不动"""
        if row < 0 or row >= self._pages.count():
            return
        self._pages.setCurrentIndex(row)
        item = self._nav.item(row)
        if item is not None and hasattr(self, "_header_sub"):
            self._header_sub.setText(item.text())
        page = self._pages.currentWidget()
        if isinstance(page, QScrollArea):
            page.verticalScrollBar().setValue(0)

    def _field(self, v, label: str, content, hint: str = ""):
        """一行设置：左侧固定宽标签右对齐，右侧控件（或布局）占满剩余宽度。

        标签固定宽度而不是各写各的冒号，字段左边才是一条直线——工作台里
        的执行轨迹、授权列表都是这种表格化对齐，设置窗口沿用同一套。
        """
        row = QHBoxLayout()
        row.setSpacing(theme.SP["m"])
        lab = QLabel(label)
        lab.setObjectName("settingsFieldLabel")
        lab.setFixedWidth(self.FIELD_LABEL_W)
        lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(lab)
        if isinstance(content, QLayout):
            row.addLayout(content, 1)
        else:
            row.addWidget(content, 1)
        v.addLayout(row)
        if hint:
            h = QLabel(hint)
            h.setObjectName("settingsHint")
            h.setWordWrap(True)
            h.setContentsMargins(self.FIELD_LABEL_W + theme.SP["m"], 0, 0,
                                 theme.SP["xs"])
            v.addWidget(h)

    def _status_row(self, button, status) -> QVBoxLayout:
        """操作按钮 + 结果文案：都缩进到字段控件那一列，读起来是一条竖线。

        状态文案单独占一行：连接结果里有模型名和脱敏 Key，挤在按钮右边会
        折成两三行，按钮反而被压窄。
        """
        indent = self.FIELD_LABEL_W + theme.SP["m"]
        box = QVBoxLayout()
        box.setSpacing(theme.SP["xs"])
        row = QHBoxLayout()
        row.setContentsMargins(indent, theme.SP["xs"], 0, 0)
        row.addWidget(button)
        row.addStretch(1)
        box.addLayout(row)
        status.setContentsMargins(indent, 0, 0, 0)
        box.addWidget(status)
        return box

    def _toggle(self, v, box):
        """勾选项同样缩进到控件列，和上面的输入框左边缘对齐。"""
        row = QHBoxLayout()
        row.setContentsMargins(self.FIELD_LABEL_W + theme.SP["m"], 0, 0, 0)
        row.addWidget(box, 1)
        v.addLayout(row)

    # ------------------------------------------------------------
    # 尺寸与位置
    # ------------------------------------------------------------
    @staticmethod
    def _available_screen() -> QRect:
        """当前屏幕可用区域（已排除任务栏）；抽出来便于测试注入小屏幕"""
        return QApplication.primaryScreen().availableGeometry()

    def _fit_to_content(self):
        """定一个桌面端对话框的尺寸：默认 880×610，屏幕小就按比例缩。

        不再按内容量高度——一页一屏是桌面设置的常态，内容多的一页自己滚，
        窗口不会因为状态文案变长而忽大忽小。
        """
        screen = self._available_screen()
        m = self.SCREEN_MARGIN
        width = min(self.DEFAULT_WIDTH, max(self.MIN_WIDTH,
                                            int(screen.width() * 0.72)))
        height = min(self.DEFAULT_HEIGHT, max(self.MIN_HEIGHT,
                                              int(screen.height() * 0.78)))
        width = min(width, screen.width() - 2 * m)
        height = min(height, screen.height() - 2 * m)

        if (width, height) != (self.width(), self.height()):
            self.setFixedSize(width, height)
            self._clamp_into_screen()

    def _clamp_into_screen(self):
        """把窗口夹回屏幕内（可用区域已排除任务栏）；right()/bottom() 是闭区间，故 +1"""
        screen = self._available_screen()
        m = self.SCREEN_MARGIN
        x = max(screen.left() + m,
                min(self.x(), screen.right() + 1 - m - self.width()))
        y = max(screen.top() + m,
                min(self.y(), screen.bottom() + 1 - m - self.height()))
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def show_near(self, anchor: QRect):
        """贴着角色弹出设置窗口。

        早先是按固定偏移摆放，助手默认待在屏幕右下角，设置窗口的右侧和底部
        会跑到屏幕外（实测右下溢出 34px、底部溢出 114px），保存/退出按钮看不见
        也点不到。现在按屏幕定尺寸，再夹紧到屏幕内。
        """
        self._fit_to_content()
        screen = self._available_screen()
        x, y = anchor.x() - 80, anchor.y() - 260
        if y + self.height() > screen.bottom() + 1:
            y = anchor.y() + anchor.height() + 16 - self.height()   # 上方放不下就挂到下方
        self.move(x, y)
        self._clamp_into_screen()

        self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self, event):
        """无论从右键菜单还是托盘打开，显示前都按当前内容重新量一次尺寸"""
        self._fit_to_content()
        # 工作台聊天栏可以直接切模型；设置窗若还停在旧值，用户下次点一次
        # 「保存」就会把刚切的模型顶回去。每次打开都对齐真实生效值。
        try:
            self._model.setCurrentText(config.DEEPSEEK_MODEL)
            idx = self._reasoning.findData(config.REASONING_EFFORT)
            if idx >= 0:
                self._reasoning.setCurrentIndex(idx)
        except Exception:  # noqa: BLE001 控件尚未建好时不该挡住开窗
            pass
        super().showEvent(event)

    # ------------------------------------------------------------
    # 整窗拖动
    # ------------------------------------------------------------
    def eventFilter(self, obj, event):
        """标题栏空白处按下可拖整窗。

        窗口现在是固定尺寸的桌面对话框，没有可拖的边角；不留这个抓手里
        就只能靠标题栏文字拖。落在按钮上的事件由子控件自己吃掉。
        """
        if obj is self._header:
            kind = event.type()
            if kind == QEvent.MouseButtonPress:
                self._drag_begin(event)
            elif kind == QEvent.MouseMove:
                self._drag_move(event)
            elif kind in (QEvent.MouseButtonRelease, QEvent.Leave):
                self._drag_pos = None
        return super().eventFilter(obj, event)

    def _drag_begin(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()

    def _drag_move(self, event):
        if event.buttons() & Qt.LeftButton and self._drag_pos is not None:
            self.move(event.globalPos() - self._drag_pos)
            self._clamp_into_screen()      # 拖到屏幕外就贴边停住，窗口跑不丢

    # ------------------------------------------------------------
    # AI 配置交互
    # ------------------------------------------------------------
    def _toggle_key_visible(self, checked: bool):
        """API Key 明文/密文切换"""
        self._api_key.setEchoMode(QLineEdit.Normal if checked
                                  else QLineEdit.Password)
        self._eye.setText("隐藏" if checked else "显示")

    def _current_ai_config(self):
        return (self._api_key.text().strip(),
                self._base_url.text().strip() or config.DEEPSEEK_BASE_URL,
                self._model.currentText().strip() or config.DEEPSEEK_MODEL)

    def _toggle_advanced(self, shown: bool):
        """展开/收起高级设置：只改可见性与按钮文字，窗口尺寸不跳。"""
        self._adv.setVisible(bool(shown))
        self._adv_btn.setText("高级设置 ▴" if shown else "高级设置 ▾")

    def _update_ai_hint(self, *_args):
        """一句话说清「现在用哪家、还差什么」，不让用户在字段里猜。"""
        if not hasattr(self, "_ai_hint"):
            return
        name = self._provider.currentData() or "custom"
        prof = config.profile(name)
        model = (self._model.currentText().strip()
                 if hasattr(self, "_model") else "") or prof["model"]
        if prof["no_key"]:
            self._ai_hint.setText(
                f"当前用「{prof['label']}」：本机服务不用填 Key，地址通就能聊。")
        elif str(self._api_key.text()).strip():
            self._ai_hint.setText(
                f"当前用「{prof['label']}」· {model}；Key 已填，点「保存」生效。")
        else:
            self._ai_hint.setText(
                f"还差一步：把「{prof['label']}」的 API Key 填到下面就能开始聊。")

    def _on_provider_changed(self, _idx: int = 0):
        """切接入方式：把这一档已存的值（没存过就用预设）填进输入框。

        已经填过 Key 的档切回来仍然是原来那把 Key；换到没配过的新档，
        输入框清空、地址换成预设——不让上一次的 Key 串到别家去。
        """
        name = self._provider.currentData() or "custom"
        prof = config.profile(name)
        self._base_url.setText(prof["base_url"])
        self._api_key.setText(prof["api_key"])
        self._model.clear()
        self._model.addItems(prof["models"])
        if prof["model"]:
            self._model.setCurrentText(prof["model"])
        self._api_key.setPlaceholderText(
            "本机服务可留空" if prof["no_key"] else "sk-xxxxxxxxxxxxxxxx")
        if name == "custom" and not prof["base_url"]:
            # 自定义没有默认地址：直接展开高级区，别让用户到处找
            self._adv_btn.setChecked(True)
        self._update_ai_hint()

    def _on_test(self):
        """测试连接（结果由外部线程回调设置）"""
        key, url, model = self._current_ai_config()
        self._ai_status.setText("测试中...")
        self.test_ai_requested.emit(key, url, model)

    def _on_test_lora(self):
        """测试本地微调模型能不能加载（结果由外部线程回调设置）"""
        self._lora_status.setText("加载中（可能要几十秒）...")
        self.test_lora_requested.emit(
            self._lora_base.text().strip() or config.LORA_BASE_MODEL,
            self._lora_adapter.text().strip() or config.LORA_ADAPTER_PATH,
            self._lora_device.currentText().strip() or config.LORA_DEVICE)

    def set_lora_status(self, text: str):
        """外部更新本地微调状态文案（窗口定尺，文案变长不会挤动布局）"""
        self._lora_status.setText(text)

    def set_ai_status(self, text: str):
        """外部更新连接状态文案"""
        self._ai_status.setText(text)

    def refresh_status(self, status_text: str):
        """打开设置时同步当前 AI 状态，以及聊天栏里刚切过的模型"""
        self._ai_status.setText(status_text)
        _idx = self._provider.findData(config.ACTIVE_PROVIDER)
        if _idx >= 0 and _idx != self._provider.currentIndex():
            # 会触发 _on_provider_changed，地址/Key/模型跟着这一档一起换
            self._provider.setCurrentIndex(_idx)
        elif self._model.currentText() != config.DEEPSEEK_MODEL:
            self._model.setCurrentText(config.DEEPSEEK_MODEL)
        self._update_ai_hint()

    def refresh_lora_status(self, status_text: str):
        """打开设置时同步当前本地微调状态（只改文字，不动窗口尺寸）"""
        self._lora_status.setText(status_text)

    def _save(self):
        """保存设置（含 AI 配置）"""
        self.personality_changed.emit(self._persona.currentText())
        self.autostart_changed.emit(self._autostart.isChecked())
        self.proactive_changed.emit(self._proactive.isChecked())
        self.doc_changed.emit(self._doc.isChecked())
        self.pexels_key_changed.emit(self._pexels.text().strip())
        self.vision_config_changed.emit(
            self._vision.text().strip(),
            self._vision_url.text().strip() or config.VISION_URL_DEFAULT,
            self._vision_model.text().strip() or config.VISION_MODEL_DEFAULT)
        self.websearch_key_changed.emit(self._websearch.text().strip())
        self.reasoning_changed.emit(self._reasoning.currentData() or "auto")
        # 先把当前编辑的这一档存下来并激活，再广播 AI 配置——否则用设置窗口
        # 换供应商后，下一句话仍会用旧档发出去。
        _name = self._provider.currentData() or "custom"
        config.save_profile(_name, self._base_url.text().strip(),
                            self._api_key.text().strip(),
                            self._model.currentText().strip())
        config.activate_profile(_name)
        config.set_fallback_profile(self._fallback.currentData() or "")
        self.ai_config_changed.emit(*self._current_ai_config())
        self.lora_config_changed.emit(
            self._lora_enabled.isChecked(),
            self._lora_base.text().strip(),
            self._lora_adapter.text().strip(),
            self._lora_device.currentText().strip())
        # 原来保存后窗口立刻消失，用户分不清是「保存成功」还是「取消/崩了」。
        # 先在按钮上给一句可见结果，再延时关闭，下次打开时按钮已复位。
        self._save_btn.setText("已保存 ✓")
        self._save_btn.setEnabled(False)

        def _finish():
            self._save_btn.setText("保存")
            self._save_btn.setEnabled(True)
            self.close()
        # 定时器挂在窗口上：窗口先被回收时它一起消失。用模块级 singleShot 时，
        # 回调会在已析构的控件上执行（整窗测试里就是这条把堆写坏）。
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(_finish)
        self._save_timer.start(900)
        logger.info("[Settings] 设置已保存")

    def keyPressEvent(self, event):
        """Esc 关闭设置窗口（不退出程序）"""
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        """支持拖动设置窗口"""
        self._drag_begin(event)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        self._drag_move(event)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)


# ============================================================
# 系统托盘
# ============================================================
class TrayIcon(QSystemTrayIcon):
    """系统托盘：显示角色图标，右键可退出"""

    exit_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    preview_requested = pyqtSignal()
    workspace_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setToolTip("桌面AI助手 · 凌零")
        self.setIcon(self._make_icon())

        menu = QMenu()
        act_workspace = QAction("打开工作台（可最大化）", menu)
        act_workspace.triggered.connect(self.workspace_requested.emit)
        act_show = QAction("显示设置", menu)
        act_show.triggered.connect(self.settings_requested.emit)
        act_preview = QAction("助手预览", menu)
        act_preview.triggered.connect(self.preview_requested.emit)
        act_exit = QAction("退出", menu)
        act_exit.triggered.connect(self.exit_requested.emit)
        menu.addAction(act_workspace)
        menu.addAction(act_show)
        menu.addAction(act_preview)
        menu.addSeparator()
        menu.addAction(act_exit)
        self.setContextMenu(menu)

    @staticmethod
    def _make_icon():
        """托盘图标：优先用 assets/icon.png，缺失时程序化生成骑士徽章"""
        import os
        from framework.utils import resource_path
        icon_png = resource_path(os.path.join("assets", "icon.png"))
        if os.path.exists(icon_png):
            from PyQt5.QtGui import QIcon
            return QIcon(icon_png)

        # 骑士徽章兜底：橙色环 + 奶油内圆 + 银灰头盔（配色同 assets/icon）
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(224, 123, 57))
        p.drawEllipse(1, 1, 62, 62)
        p.setBrush(QColor(255, 243, 224))
        p.drawEllipse(5, 5, 54, 54)
        # 盔顶羽饰（红色，先画让盔体压住根部）
        p.setBrush(QColor(214, 88, 68))
        p.drawEllipse(27, 6, 10, 14)
        # 盔体（银灰圆顶）
        p.setBrush(QColor(172, 172, 176))
        p.setPen(QColor(62, 58, 54))
        p.drawEllipse(18, 14, 28, 32)
        # 面甲观察缝
        p.setBrush(QColor(62, 58, 54))
        p.setPen(Qt.NoPen)
        p.drawRect(22, 28, 20, 4)
        # 颈甲
        p.setBrush(QColor(140, 140, 144))
        p.drawRect(21, 42, 22, 5)
        p.end()
        from PyQt5.QtGui import QIcon
        return QIcon(pm)
