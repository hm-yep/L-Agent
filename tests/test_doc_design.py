# -*- coding: utf-8 -*-
"""模型自主设计（design / layout）的解析与渲染验证"""

from framework.doc_generator import (apply_design, generate, resolve_design)


def test_resolve_design_style_preset():
    design = resolve_design({"design": {"style": "warm"}})
    assert design["theme"] == (0xD9, 0x66, 0x1F)
    assert design["accent"] == (0xF7, 0xA3, 0x3B)
    assert design["decor"] == "circles"


def test_resolve_design_palette_overrides_preset():
    design = resolve_design({"design": {
        "style": "tech",
        "palette": {"primary": "#112233", "accent": "红色"},
        "font": "宋体",
        "density": "airy"}})
    assert design["theme"] == (0x11, 0x22, 0x33)
    assert design["accent"] == (0xD9, 0x30, 0x2B)
    assert design["font"] == "宋体"
    assert design["density"] == "airy"


def test_resolve_design_invalid_values_dropped():
    design = resolve_design({"design": {
        "style": "不存在", "density": "huge", "decor": "爆炸", "font": "x"}})
    assert design == {}


def test_apply_design_keeps_unset_fields():
    palette = {"theme": (1, 2, 3), "accent": (4, 5, 6)}
    apply_design(palette, {"theme": (9, 9, 9), "font": "宋体"})
    assert palette["theme"] == (9, 9, 9)
    assert palette["font"] == "宋体"
    assert palette["accent"] == (4, 5, 6)


def _slide_text(path, index):
    from pptx import Presentation
    slide = list(Presentation(path).slides)[index]
    return "\n".join(sp.text_frame.text for sp in slide.shapes
                     if getattr(sp, "has_text_frame", False))


def test_ppt_stats_layout(tmp_path):
    path = str(tmp_path / "stats.pptx")
    ok, err = generate("ppt", {
        "title": "经营数据", "design": {"style": "tech"},
        "slides": [{"title": "核心指标", "layout": "stats",
                    "stats": [{"label": "营收", "value": "1.2 亿"},
                              {"label": "续费率", "value": "88%"}]}]}, path)
    assert ok, err
    text = _slide_text(path, 1)
    assert "1.2 亿" in text and "88%" in text and "续费率" in text


def test_ppt_timeline_layout(tmp_path):
    path = str(tmp_path / "timeline.pptx")
    ok, err = generate("ppt", {
        "title": "路线图",
        "slides": [{"title": "节奏", "layout": "timeline",
                    "timeline": [{"time": "Q1", "text": "渠道下沉"},
                                 {"time": "Q2", "text": "试点复制"}]}]}, path)
    assert ok, err
    text = _slide_text(path, 1)
    assert "Q1" in text and "渠道下沉" in text and "Q2" in text


def test_ppt_compare_layout(tmp_path):
    path = str(tmp_path / "compare.pptx")
    ok, err = generate("ppt", {
        "title": "方案对比",
        "slides": [{"title": "两种路径", "layout": "compare",
                    "compare": {
                        "left": {"title": "自研", "items": ["可控", "周期长"]},
                        "right": {"title": "采购", "items": ["见效快", "依赖厂商"]}}}]},
        path)
    assert ok, err
    text = _slide_text(path, 1)
    assert "自研" in text and "可控" in text and "采购" in text and "见效快" in text


def test_ppt_steps_layout(tmp_path):
    path = str(tmp_path / "steps.pptx")
    ok, err = generate("ppt", {
        "title": "实施流程",
        "slides": [{"title": "三步走", "layout": "steps",
                    "steps": ["调研", "试点", "推广"]}]}, path)
    assert ok, err
    text = _slide_text(path, 1)
    assert "调研" in text and "试点" in text and "推广" in text


def test_ppt_layout_without_payload_falls_back(tmp_path):
    path = str(tmp_path / "fallback.pptx")
    ok, err = generate("ppt", {
        "title": "回退",
        "slides": [{"title": "页", "layout": "stats",
                    "bullets": ["普通要点"]}]}, path)
    assert ok, err
    assert "普通要点" in _slide_text(path, 1)


def test_word_stats_become_table(tmp_path):
    path = str(tmp_path / "stats.docx")
    ok, err = generate("doc", {
        "title": "周报",
        "sections": [{"heading": "指标",
                      "stats": [{"label": "营收", "value": "1.2 亿"}]}]}, path)
    assert ok, err
    import docx
    table = docx.Document(path).tables[0]
    assert table.rows[1].cells[0].text == "营收"
    assert table.rows[1].cells[1].text == "1.2 亿"


def test_word_steps_become_numbered_lines(tmp_path):
    path = str(tmp_path / "steps.docx")
    ok, err = generate("doc", {
        "title": "流程",
        "sections": [{"heading": "实施", "steps": ["调研", "试点", "推广"]}]},
        path)
    assert ok, err
    import docx
    texts = [p.text for p in docx.Document(path).paragraphs]
    assert "1. 调研" in texts and "3. 推广" in texts


def test_pdf_compare_renders(tmp_path):
    path = str(tmp_path / "compare.pdf")
    ok, err = generate("pdf", {
        "title": "对比", "sections": [{"heading": "方案",
                                       "compare": {
                                           "left": {"title": "A", "items": ["成本低"]},
                                           "right": {"title": "B", "items": ["见效快"]}}}]},
        path)
    assert ok, err
    from pypdf import PdfReader
    text = "".join(page.extract_text() or "" for page in PdfReader(path).pages)
    compact = "".join(text.split())
    assert "成本低" in compact and "见效快" in compact


def test_html_compare_renders(tmp_path):
    path = str(tmp_path / "compare.html")
    ok, err = generate("html", {
        "title": "对比", "sections": [{"heading": "方案",
                                       "compare": {
                                           "left": {"title": "A", "items": ["成本低"]},
                                           "right": {"title": "B", "items": ["见效快"]}}}]},
        path)
    assert ok, err
    with open(path, encoding="utf-8") as f:
        text = f.read()
    assert "<th>A</th>" in text and "成本低" in text and "见效快" in text


def test_cover_date_survives_english_windows(monkeypatch, tmp_path):
    """封面日期不许依赖系统 locale。

    Windows 的 time.strftime 会把格式串按 ANSI 代码页编码：格式串里写
    「年 / 月 / 日」，在英文系统（cp1252）上直接抛 UnicodeEncodeError，
    整份文档生成失败。CI 的三条红用例就是这么来的（本机是中文代码页，
    所以本地永远看不到）。这里把 strftime 换成「一见非 ASCII 格式串就抛」
    的替身，等价于在英文 Windows 上跑。
    """
    import re
    import time as time_mod

    real_strftime = time_mod.strftime

    def strict_strftime(fmt, *args):
        if not fmt.isascii():
            raise UnicodeEncodeError("locale", fmt, 0, len(fmt),
                                     "encoding error")
        return real_strftime(fmt, *args)

    monkeypatch.setattr(time_mod, "strftime", strict_strftime)
    for kind, suffix in (("doc", "docx"), ("pdf", "pdf")):
        path = str(tmp_path / ("date." + suffix))
        ok, err = generate(kind, {"title": "日期", "sections": [{"heading": "章"}]},
                           path)
        assert ok, err
    import docx
    paragraphs = "\n".join(p.text for p in docx.Document(
        str(tmp_path / "date.docx")).paragraphs)
    assert re.search(r"\d{4} 年 \d{2} 月 \d{2} 日", paragraphs), paragraphs
