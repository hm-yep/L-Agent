# -*- coding: utf-8 -*-
"""微交互：选项卡的柔和投影 —— 选中浮起、悬停扩散、按下收拢。

高级感很大一部分来自「这些块是浮在纸上的」这一层关系：选中项底下有一圈
很淡的投影，鼠标移上去投影略微扩散，按下去收一圈。

实现只挂在小控件上（导航项、分段切换），不挂大面积滚动区——
QGraphicsDropShadowEffect 会让该控件走离屏合成，挂在对话流上会把滚动拖慢。
"""

from PyQt5.QtCore import QEvent, QObject
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QGraphicsDropShadowEffect


def _rgba(rgb, alpha: int) -> QColor:
    c = QColor(*rgb)
    c.setAlpha(alpha)
    return c


def soft_shadow(widget, blur: int = 16, dy: int = 3, alpha: int = 26,
                rgb=(60, 52, 38)):
    """给控件挂一层柔和投影，返回 effect 供后续调参。"""
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    eff.setColor(_rgba(rgb, alpha))
    widget.setGraphicsEffect(eff)
    return eff


class HoverLift(QObject):
    """选中态常驻一层淡投影；悬停扩散、按下收拢。

    ``rest``/``lift`` 都是 (blur, dy, alpha) 三元组。
    """

    def __init__(self, widget, rest=(14, 2, 18), lift=(20, 4, 30),
                 press=(9, 1, 36), rgb=(60, 52, 38)):
        super().__init__(widget)
        self._w = widget
        self._rest = rest
        self._lift = lift
        self._press = press
        self._rgb = rgb
        self._eff = soft_shadow(widget, rest[0], rest[1], rest[2], rgb)
        # 未选中时先关掉：8 个导航项各开一层投影没必要
        self._eff.setEnabled(False)
        widget.installEventFilter(self)

    def _apply(self, spec):
        blur, dy, alpha = spec
        self._eff.setBlurRadius(blur)
        self._eff.setOffset(0, dy)
        self._eff.setColor(_rgba(self._rgb, alpha))

    def set_active(self, on: bool):
        """选中 -> 开投影；未选中 -> 关掉（同时恢复 rest 参数）。"""
        if bool(on) == self._eff.isEnabled():
            return
        self._eff.setEnabled(bool(on))
        self._apply(self._rest)
        self._w.update()

    def eventFilter(self, obj, event):
        if obj is self._w and self._eff.isEnabled():
            kind = event.type()
            if kind == QEvent.Enter:
                self._apply(self._lift)
            elif kind == QEvent.Leave:
                self._apply(self._rest)
            elif kind == QEvent.MouseButtonPress:
                self._apply(self._press)
            elif kind == QEvent.MouseButtonRelease:
                self._apply(self._lift)
        return False
