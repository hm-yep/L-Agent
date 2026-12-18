# -*- coding: utf-8 -*-
"""统一字体系统：一套字体栈 + 清晰字号阶梯 + 高 DPI 设置。

背景：历史上界面各控件只写 font-size、不写 font-family，Windows 下会
回退到 Qt 默认字体（中文常是宋体，发虚带衬线），字号也是 11~19 乱用。
本模块把「字体栈 / 字号 / 字重」集中定义，所有窗口统一引用，避免字体
不统一、发虚、偏小的问题。

字体栈优先用现代无衬线体：
  * 西文/数字：Segoe UI（Windows 系统 UI 字体，比 Arial 清爽）；
  * 中文：微软雅黑 UI（界面专用字面，比普通雅黑更利落）→ 等线 →
    思源黑体 → 苹方，最后 sans-serif 兜底。
跨平台（macOS / Linux）也能平滑降级，不依赖某一台机器的特定字体。

用法：
    from ui.typography import install_app_fonts, FONT_STACK, SZ, WT
    install_app_fonts(app)                    # main.py 里建好 QApplication 后调用
    # 或在 QSS 里用占位符替换：
    qss = QSS_TEMPLATE.replace("__FONT_STACK__", FONT_STACK)
                      .replace("__FS_BODY__", str(SZ["body"]))
"""

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

# ---- 字体栈（Qt QSS 的 font-family 值）----------------------------------
# 顺序：Inter（2025-2026 工具类产品的通行 UI 字体，装了就用）→ Windows 11 的
# Segoe UI Variable（小字号更清晰）→ Segoe UI → 中文黑体族。CJK 字形由后面
# 的中文字体逐字回退，西文与数字始终拿到最利落的字面。
FONT_STACK = (
    '"Segoe UI", "Inter", "Microsoft YaHei UI", "Microsoft YaHei", '
    '"DengXian", "Source Han Sans SC", "Noto Sans CJK SC", '
    '"PingFang SC", "Hiragino Sans GB", sans-serif'
)
# 等宽栈：仅给代码/哈希/时间戳等需要对齐的场景使用
MONO_STACK = (
    '"Cascadia Mono", "Cascadia Code", "Consolas", '
    '"SF Mono", "Menlo", monospace'
)

# ---- 字号阶梯（px，对标 WorkBuddy：精致克制、层级分明）----------------
# 取值思路：这是高分屏界面字体栈 + 已开高 DPI，字号无需做大也清晰锐利。
# 参照 WorkBuddy 实测：品牌 15 / 页面标题 17 / 正文 13~14 / 导航 13 /
# 输入框 14 / 辅助与分组 11~12。层级靠字重与颜色区分，不靠一味放大。
SZ = {
    "micro": 11,    # 极次要：角标、分组标题、版本号
    "caption": 12,  # 辅助说明、时间戳、状态栏
    "small": 13,    # 表格单元格、导航项、次级正文
    "body": 14,     # 正文、输入框、占位文案（默认档）
    "lead": 15,     # 强调正文、主按钮
    "subtitle": 16,  # 区块小标题、品牌副标题
    "title": 17,    # 页面标题
    "brand": 15,    # 左侧品牌主标题（比页面标题小，靠字重突出）
    # 21 号只给页面主标题用：和 12 号说明形成 2 倍落差，
    # 这种「大标题 + 小字」的落差是纸品排印感的骨架，不是靠放大正文堆出来的
    "display": 22,
}

# ---- 字重（QSS font-weight 用数字，Qt5 支持 100~900）--------------------
WT = {
    "regular": 400,
    "medium": 500,
    "semibold": 600,
    "bold": 700,
}

# 应用级默认字号（桌宠等未显式设字号的窗口会继承）
_APP_POINT_SIZE = 10


def enable_high_dpi() -> None:
    """在 QApplication 创建【之前】调用，让高分屏文字清晰不发虚。

    Qt5 默认可能不开缩放，导致 125%/150% 屏上文字模糊、控件偏小。
    这两个属性必须在 QApplication 实例化前设置才生效。
    """
    from PyQt5.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)


def app_font(point_size: int = None) -> QFont:
    """构造应用级默认 QFont（界面字体栈，带抗锯齿提示）。

    清晰度的两个关键：
      * 西文先走 Segoe UI（Windows 上最锐的静态 UI 字体），中文再逐字回退到
        微软雅黑 UI——把 Inter 放在最前面时，没装 Inter 的机器会落到可变字体
        Segoe UI Variable，Qt5 渲染它是虚的；
      * hinting 用 FullHinting：笔画对齐到像素栅格，小字号下不糊。
    """
    f = QFont()
    families = [
        "Segoe UI", "Inter", "Microsoft YaHei UI", "Microsoft YaHei",
        "Segoe UI Variable Text", "DengXian", "Source Han Sans SC",
        "Noto Sans CJK SC", "PingFang SC", "sans-serif",
    ]
    f.setFamilies(families)
    f.setPointSize(point_size or _APP_POINT_SIZE)
    f.setStyleStrategy(QFont.PreferAntialias)
    f.setHintingPreference(QFont.PreferFullHinting)
    return f


def install_app_fonts(app) -> None:
    """给 QApplication 装统一默认字体（字号由 QSS 按控件再细化）。"""
    app.setFont(app_font())


def qss_tokens() -> dict:
    """返回 QSS 占位符 -> 值的映射，供各窗口 _qss() 统一替换。"""
    return {
        "__FONT_STACK__": FONT_STACK,
        "__MONO_STACK__": MONO_STACK,
        **{"__FS_%s__" % k.upper(): str(v) for k, v in SZ.items()},
    }


def apply_qss_tokens(qss: str) -> str:
    """把字体 tokens 替换进 QSS 文本。"""
    for key, value in qss_tokens().items():
        qss = qss.replace(key, value)
    return qss
