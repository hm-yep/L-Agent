# -*- coding: utf-8 -*-
"""桌宠右键菜单：一张自绘的深色浮层卡，不再是系统 QMenu。

原来的右键菜单是一张 14 项平铺的原生 QMenu：灰底、无图标、无分组，
贴在壁纸上像一块系统设置的残留，和旁边的深色气泡完全不是一套语言。

这里换成一张圆角浮层卡：

  * **品牌头**：名字 + 一句定位（「这是谁在说话」只需一眼）；
  * **一枚主操作**「打开工作台」——整张卡唯一上色的行，其余全部无彩；
  * **分组标题 + 线框图标行**，分组顺序与工作台左导航对齐；
  * **设置 / 退出**压在卡片底部，退出单独染成危险色。

样式（``#petMenu`` 段）全部写在 ``ui/theme.py``，本文件只负责结构与行为；
文本、图标、回调由 ``ui/pet_window.py`` 传入，这样「菜单里有什么」只有一处
出处，不会和真正接线的地方各说一套。
"""

from PyQt5.QtCore import Qt, QPoint, QSize
from PyQt5.QtWidgets import (QApplication, QFrame, QGraphicsDropShadowEffect,
                             QLabel, QPushButton, QVBoxLayout, QWidget)

from ui import theme
from ui.icons import icon

PANEL_W = 248      # 卡片宽度：放得下「自我进化与记忆…」又不会空荡
ROW_H = 32         # 普通行高
PRIMARY_H = 36     # 主操作行高：比普通行高半档，靠尺寸而不是颜色抢戏
PAD = 8            # 卡片内边距


class PetMenu(QWidget):
    """右键菜单浮层。用法：add_brand / add_primary / add_section / add_row。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        # Qt.Popup：点卡片外面自动收起，且不吃走主窗口焦点
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint
                            | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setObjectName("petMenuPopup")

        outer = QVBoxLayout(self)
        margin = theme.SP["s"]
        # 外层留白用来放投影：投影画不出卡片自身的边界
        outer.setContentsMargins(margin, margin, margin, margin)

        self._panel = QWidget(self)
        self._panel.setObjectName("petMenu")
        self._panel.setFixedWidth(PANEL_W)
        outer.addWidget(self._panel)

        self._box = QVBoxLayout(self._panel)
        self._box.setContentsMargins(PAD, PAD + 2, PAD, PAD)
        self._box.setSpacing(1)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(theme.Q("SHADOW"))
        self._panel.setGraphicsEffect(shadow)

        self._rows = []

    # ============================================================
    # 结构
    # ============================================================
    def add_brand(self, title: str, subtitle: str):
        """品牌头：名字一行、定位一行，后面跟一条发丝线收口。"""
        name = QLabel(title, self._panel)
        name.setObjectName("petMenuBrand")
        tag = QLabel(subtitle, self._panel)
        tag.setObjectName("petMenuTag")
        self._box.addWidget(name)
        self._box.addWidget(tag)
        self.add_rule()

    def add_primary(self, text: str, icon_name: str, callback):
        """整张卡唯一的主操作：实心强调色块。"""
        return self._row(text, icon_name, callback, "petMenuPrimary",
                         "ACCENT_TEXT", PRIMARY_H)

    def add_section(self, title: str):
        """分组标题：11px 次级灰，只当分隔，不做装饰。"""
        label = QLabel(title, self._panel)
        label.setObjectName("petMenuSection")
        self._box.addSpacing(theme.SP["xs"])
        self._box.addWidget(label)

    def add_row(self, text: str, icon_name: str, callback, danger: bool = False):
        """普通行：透明底 + 悬停高亮；danger 只给「退出」这种不可逆动作。"""
        return self._row(text, icon_name, callback,
                         "petMenuDanger" if danger else "petMenuRow",
                         "BAD" if danger else "FLOAT_TEXT", ROW_H)

    def add_rule(self):
        """发丝分割线：靠 1px 描边分层，不画灰块。"""
        self._box.addSpacing(theme.SP["xs"])
        line = QFrame(self._panel)
        line.setObjectName("petMenuRule")
        line.setFixedHeight(1)
        line.setFrameShape(QFrame.NoFrame)
        self._box.addWidget(line)
        self._box.addSpacing(theme.SP["xs"])

    # ============================================================
    # 内部
    # ============================================================
    def _row(self, text: str, icon_name: str, callback, obj_name: str,
             color_key: str, height: int) -> QPushButton:
        btn = QPushButton(text, self._panel)
        btn.setObjectName(obj_name)
        # 浮层文字色在深浅两套主题里是同一个值，图标一次着色即可
        btn.setIcon(icon(icon_name, theme.T(color_key), 16))
        btn.setIconSize(QSize(16, 16))
        btn.setFixedHeight(height)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.clicked.connect(lambda: self._run(callback))
        self._box.addWidget(btn)
        self._rows.append(btn)
        return btn

    def _run(self, callback):
        """先收起浮层再执行：回调多半会弹工作台或对话框，卡片不该压在它们上面。"""
        self.close()
        if callback is not None:
            callback()

    # ============================================================
    # 弹出
    # ============================================================
    def popup_at(self, pos: QPoint):
        """在鼠标处弹出；右侧/下方放不下时自动翻到屏幕内。

        桌宠默认待在屏幕右下角，所以下方基本都放不下——这时向上弹，
        而不是把卡片硬挤在屏幕底边（挤上去就盖住了角色本身）。
        """
        self.adjustSize()
        screen = None
        try:
            screen = QApplication.screenAt(pos)
        except AttributeError:      # 老版本 PyQt5 没有 screenAt
            screen = None
        screen = screen or QApplication.primaryScreen()
        geo = screen.availableGeometry()

        w, h = self.width(), self.height()
        x, y = pos.x(), pos.y()
        if x + w > geo.right() + 1:
            x = geo.right() + 1 - w
        if y + h > geo.bottom() + 1:
            y = pos.y() - h
        x = max(geo.left(), x)
        y = max(geo.top(), y)
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)
