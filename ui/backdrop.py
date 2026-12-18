# -*- coding: utf-8 -*-
"""极简底纹：只为一件事服务——让大面积底色不像「塑料板」。

高级感来自排印与留白，不来自装饰。所以这里只做两件极轻的事：

  * 一层垂直的明暗过渡（上略亮、下略暗，模拟纸面受光），幅度只有 2%；
  * 一层 3~7% 的颗粒，接近看不见，但能消掉纯色的"塑料感"。

不加任何笔触、色斑、渐变彩条——那会把工具界面变成海报。
"""

from __future__ import annotations

import random

from PyQt5.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PyQt5.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPixmap
from PyQt5.QtWidgets import QLabel, QVBoxLayout, QWidget

from . import theme

_GRAIN_SIZE = 128
_grain_cache = {}


def _grain(light: bool) -> QPixmap:
    """极淡的颗粒图：几乎看不见，只负责去掉纯色的塑料感。"""
    key = bool(light)
    cached = _grain_cache.get(key)
    if cached is not None:
        return cached
    img = QImage(_GRAIN_SIZE, _GRAIN_SIZE, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    rnd = random.Random(20261216)      # 固定种子：每次启动一致，截图可比对
    for y in range(_GRAIN_SIZE):
        for x in range(_GRAIN_SIZE):
            a = rnd.randint(3, 7)
            v = 0 if light else 255
            img.setPixel(x, y, (a << 24) | (v << 16) | (v << 8) | v)
    pix = QPixmap.fromImage(img)
    _grain_cache[key] = pix
    return pix


def compose(size: QSize, name: str) -> QPixmap:
    """底色 + 极轻的垂直明暗 + 极轻颗粒。"""
    w, h = max(1, size.width()), max(1, size.height())
    pal = theme.palette(name)
    light = name == "light"
    pm = QPixmap(w, h)
    pm.fill(QColor(pal["BG"]))
    p = QPainter(pm)
    p.setPen(Qt.NoPen)

    # 上亮下暗，幅度 2%：像一张被顶部灯光照着的纸，而不是一块均匀色板
    grad = QLinearGradient(0, 0, 0, h)
    grad.setColorAt(0.0, QColor(255, 255, 255, 14 if light else 10))
    grad.setColorAt(1.0, QColor(0, 0, 0, 8 if light else 14))
    p.setBrush(QBrush(grad))
    p.drawRect(QRect(0, 0, w, h))

    p.setBrush(QBrush(_grain(light)))
    p.drawRect(QRect(0, 0, w, h))
    p.end()
    return pm


class BackdropWidget(QWidget):
    """窗口底层：只铺上面那层极简底纹，子控件全部透明叠在上面。"""

    DEBOUNCE_MS = 80

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pm = None
        self._pm_size = QSize()
        self._pm_theme = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.DEBOUNCE_MS)
        self._timer.timeout.connect(self._rebuild)
        theme.on_theme_change(lambda _n, _p: self.refresh_backdrop())

    def refresh_backdrop(self):
        self._pm = None
        self._timer.start()

    def _rebuild(self):
        self._pm = compose(self.size(), theme.get_theme())
        self._pm_size = self.size()
        self._pm_theme = theme.get_theme()
        self.update()

    def resizeEvent(self, event):
        self._timer.start()
        super().resizeEvent(event)

    def paintEvent(self, event):
        name = theme.get_theme()
        if self._pm is None or self._pm_theme != name:
            self._pm = compose(self.size(), name)
            self._pm_size = self.size()
            self._pm_theme = name
        p = QPainter(self)
        if self._pm_size == self.size():
            p.drawPixmap(QPoint(0, 0), self._pm)
        else:
            p.drawPixmap(self.rect(), self._pm)


class CoverHeader(QWidget):
    """导航顶部的品牌区：只靠排印——一枚细描边小标签 + 大字 + 一行小字。

    参考那类纸品卡片的结构：最上面一行是「SKILL 01 / 04」这种细描边角标，
    下面才是大字标题。高级感全部来自这个字号落差与那圈 1px 细线。
    """

    def __init__(self, title: str, subtitle: str, kicker: str = "WORKBENCH · 01",
                 parent=None):
        super().__init__(parent)
        self.setObjectName("brandBlock")
        self._kicker = QLabel(kicker, self)
        self._kicker.setObjectName("brandKicker")
        self._title = QLabel(title, self)
        self._title.setObjectName("brand")
        self._sub = QLabel(subtitle, self)
        self._sub.setObjectName("brandSub")
        self._sub.setWordWrap(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 4, 2, 12)
        lay.setSpacing(6)
        lay.addWidget(self._kicker, 0, Qt.AlignLeft)
        lay.addSpacing(2)
        lay.addWidget(self._title)
        lay.addWidget(self._sub)
        lay.addStretch(1)
