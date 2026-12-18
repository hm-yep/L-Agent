# -*- coding: utf-8 -*-
"""本机文件选择：把手打路径换成点一下选。

桌宠浮动输入条与工作台命令栏都要这个入口。两边各写一遍必然走样——过滤器
不一致、动作用词不一致、带空格的路径一边加引号一边不加，最后表现成「同一个
功能在两个窗口里行为不同」。所以过滤器生成与指令拼装只放这一份。

**这里不直接调用 read_doc。** 本模块只做一件事：把「动词 + 路径」写进输入框，
用户回车后仍然走 模型 → action_parser → path_guard → 授权卡 那条原路。
选文件不是绕过授权链的后门——真绕过去，「用户点同意」这一步就没有存在意义了，
而那是这个项目里少数几个自己做对的地方。

为什么用「分析一下」还是「读一下」：表格交给 analyze_data（data_tool 支持
csv / tsv / xlsx / xlsm），其余交给 read_doc。老格式 .xls 故意不归到表格组，
因为 data_tool 明确拒绝它、要求另存为 xlsx，用它当入口等于把用户送进死路。
"""

import os
import tempfile
import time
from pathlib import Path

from framework import path_guard

# 表格类：走 analyze_data
_TABLE_EXTS = (".csv", ".tsv", ".xlsx", ".xlsm")

# 弹窗下拉的分组（顺序即展示顺序），每组只取 path_guard 真允许的后缀
_GROUPS = (
    ("文档", (".docx", ".doc", ".pdf", ".pptx", ".md", ".txt")),
    ("表格", (".csv", ".tsv", ".xlsx", ".xlsm", ".xls")),
    ("代码与数据", (".py", ".cpp", ".json")),
    ("压缩包", (".zip", ".gz")),
)


def allowed_exts() -> set:
    """path_guard 真允许读的后缀。过滤器以此为准，不在别处另写一份。"""
    return set(path_guard.advertised_exts())


def file_filter() -> str:
    """QFileDialog 的过滤器串。

    「所有文件」必须放在第一项（= 默认）：只列受支持的后缀时，目录里
    绝大多数文件会被隐藏，用户看到的界面就是「只有一个文件夹可以点」，
    以为选择器坏了。默认全可见，选到暂不支持的后缀由 path_guard 在读取
    时给出明确拒绝，比「文件凭空消失」清楚得多。
    """
    allow = allowed_exts()
    parts = []
    for title, exts in _GROUPS:
        keep = [e for e in exts if e in allow]
        if keep:
            parts.append("%s (%s)" % (title, " ".join("*" + e for e in keep)))
    # 兜底：path_guard 允许、但还没归组的新后缀不要漏在过滤器外面
    grouped = {e for _t, exts in _GROUPS for e in exts}
    rest = sorted(allow - grouped)
    if rest:
        parts.append("其他 (%s)" % " ".join("*" + e for e in rest))
    return ";;".join(["所有文件 (*.*)"] + parts)


def compose_command(path: str) -> str:
    """把选中的文件拼成一句可以直接发的指令。

    带空格的路径必须用引号包住（Windows 用户名里有空格极常见），
    解析器侧会把引号剥掉，见 action_parser._clean_path。
    """
    p = str(path or "").strip().strip('"')
    if not p:
        return ""
    ext = os.path.splitext(p)[1].lower()
    verb = "分析一下" if ext in _TABLE_EXTS else "读一下"
    return '%s "%s"' % (verb, p)


def pick_files(parent=None, start_dir: str = "") -> list:
    """弹系统文件选择框（可多选），返回选中的绝对路径列表；取消返回空列表。"""
    from PyQt5.QtWidgets import QFileDialog

    if not start_dir:
        roots = path_guard.allowed_roots()
        start_dir = str(roots[0]) if roots else ""
    paths, _ = QFileDialog.getOpenFileNames(
        parent, "选择要交给凌零的文件", start_dir, file_filter())
    return [p for p in (paths or []) if p]


def pick_file(parent=None, start_dir: str = "") -> str:
    """单选版：只取第一个结果，其余调用点不用改。"""
    picked = pick_files(parent, start_dir)
    return picked[0] if picked else ""


# 剪贴板位图（截图工具、浏览器「复制图片」、微信里复制的图）没有本地路径，
# 先落成一个 png 再走「读一下」那条原路。放系统临时目录：它是 path_guard
# 的白名单根之一；放应用数据目录反而会被敏感判定拦掉（DesktopPet 是禁区）。
_PASTE_DIR = "lingling-paste"


def save_clipboard_image(image) -> str:
    """把剪贴板里的一张位图存成本机 png，返回绝对路径；没有图返回空串。

    文件名保持 ASCII：中文名在个别视觉接口的 multipart 上传里会变成乱码。
    """
    try:
        if image is None or image.isNull():
            return ""
        folder = Path(tempfile.gettempdir()) / _PASTE_DIR
        folder.mkdir(parents=True, exist_ok=True)
        stem = "paste-%s" % time.strftime("%Y%m%d-%H%M%S")
        path = folder / (stem + ".png")
        seq = 1
        while path.exists():
            path = folder / ("%s-%d.png" % (stem, seq))
            seq += 1
        if not image.save(str(path), "PNG"):
            return ""
        return str(path)
    except (OSError, ValueError):
        return ""


def clipboard_image_path() -> str:
    """剪贴板里若只是一张位图（不是文件、不是文字），落盘后返回路径。

    剪贴板里带本机文件时（资源管理器复制的图）由调用方走文件那条路，
    这里直接返回空串，免得同一张图既当文件又当位图加两遍。
    """
    from PyQt5.QtWidgets import QApplication

    clip = QApplication.clipboard()
    mime = clip.mimeData()
    if mime is None or mime.hasUrls() or not mime.hasImage():
        return ""
    return save_clipboard_image(clip.image())
