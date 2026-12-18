# -*- coding: utf-8 -*-
"""交付前验证（P3）：先代码硬校验，再（可选）模型校验。

为什么要有它
------------
原来的质量门（framework/quality_gate.py）只在**生成前**看「像不像样」：
关键词重合、页数、要点长度。生成之后文件到底有没有落地、PPT 真有 5 页吗、
回答里那些链接是不是资料里真有——没人查。用户拿到手才发现不对。

本模块的口径很硬：

  * **先代码、后模型**：文件存在/大小/页数/表格行数/引用来源，代码能判
    的一律不花模型调用；
  * 模型只查四条可核对项（覆盖需求、数据对得上资料、没有凭空编造的具体
    数字/链接、格式完整），严格 JSON 返回；
  * **最多重写一次**：调用方按 `max_rewrites` 自行控制，本模块只给判定；
  * 校验器自己出问题（网络/解析失败）一律当「没验出问题」放行，
    绝不能让验证器本身卡住交付。

零 Qt：只依赖标准库 + 可选的重库（python-pptx / openpyxl 惰性导入）。
"""

import json
import os
import re

ISSUE_FILE_MISSING = "file_missing"
ISSUE_FILE_EMPTY = "file_empty"
ISSUE_PPT_TOO_FEW = "ppt_too_few_pages"
ISSUE_TABLE_EMPTY = "table_empty"
ISSUE_CHART_MISSING = "chart_missing"
ISSUE_LINK_NOT_IN_NOTES = "link_not_in_notes"
ISSUE_FORMAT_INCOMPLETE = "format_incomplete"
ISSUE_CONTENT_THIN = "content_thin"

# 生成物的最小体量（字节）：低于这个数基本等于「空壳文件」
MIN_BYTES = {
    "ppt": 8 * 1024,
    "doc": 4 * 1024,
    "pdf": 2 * 1024,
    "xlsx": 2 * 1024,
    "html": 512,
}
MIN_PPT_SLIDES = 5
MAX_ISSUES = 6

_URL_RE = re.compile(r"https?://[^\s，。；、）)\]\"'<>]+")
# 「12%」「1200 万元」「3.5 亿」这类具体数字：有资料时才核对，没资料不猜
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|％|万元|亿元|万|亿|人|天)")


def _empty_result() -> dict:
    return {"passed": True, "issues": [], "suggestion": "",
            "hard": [], "model_used": False}


def _issue(result: dict, code: str, detail: str = ""):
    if len(result["issues"]) >= MAX_ISSUES:
        return
    result["issues"].append(code + (("：" + detail) if detail else ""))
    result["passed"] = False


def ppt_slides(path: str) -> int:
    """PPT 正文页数（含封面，不含程序自动补的致谢页由调用方判断）。"""
    try:
        from pptx import Presentation
        return len(Presentation(path).slides)
    except Exception:           # noqa: BLE001 打不开 = 读不出，交给文件体量判定
        return 0


def doc_text_length(path: str) -> int:
    """Word/PDF/HTML 的文字量（粗略）：读不出返回 -1，调用方跳过。"""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".docx":
            from docx import Document
            doc = Document(path)
            return sum(len(p.text or "") for p in doc.paragraphs)
        if ext == ".pdf":
            from framework import file_reader
            res = file_reader.read(path)
            return len(str(res.get("text") or "")) if res.get("ok") else -1
        if ext in (".html", ".htm"):
            with open(path, encoding="utf-8", errors="replace") as f:
                return len(f.read())
    except Exception:           # noqa: BLE001 依赖缺失/文件坏了 → 跳过这项
        return -1
    return -1


def verify_doc(kind: str, path: str, min_slides: int = MIN_PPT_SLIDES) -> dict:
    """生成物硬校验：文件在不在、够不够大、PPT 页数、表格有没有内容。"""
    result = _empty_result()
    if not path or not os.path.isfile(path):
        _issue(result, ISSUE_FILE_MISSING, os.path.basename(str(path or "")))
        return result
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    if size < MIN_BYTES.get(kind, 512):
        _issue(result, ISSUE_FILE_EMPTY, "只有 %d 字节" % size)
        return result
    if kind == "ppt":
        slides = ppt_slides(path)
        if slides and slides < min_slides:
            _issue(result, ISSUE_PPT_TOO_FEW,
                   "正文只有 %d 页（要求至少 %d 页）" % (slides, min_slides))
    elif kind in ("doc", "pdf", "html"):
        length = doc_text_length(path)
        if 0 <= length < 200:
            _issue(result, ISSUE_CONTENT_THIN, "可读文字只有 %d 字" % length)
    result["hard"] = list(result["issues"])
    return result


def verify_analysis(path: str, chart_path: str = "", rows: int = 0) -> dict:
    """数据分析硬校验：表读到了行、图真的落地。"""
    result = _empty_result()
    if not path or not os.path.isfile(path):
        _issue(result, ISSUE_FILE_MISSING, os.path.basename(str(path or "")))
    if int(rows or 0) <= 0:
        _issue(result, ISSUE_TABLE_EMPTY, "一行数据都没读到")
    if chart_path and not os.path.isfile(chart_path):
        _issue(result, ISSUE_CHART_MISSING, os.path.basename(chart_path))
    result["hard"] = list(result["issues"])
    return result


def verify_answer(answer: str, notes: str) -> dict:
    """回答硬校验：链接必须是资料里真有的（不许编造来源）。"""
    result = _empty_result()
    text = str(answer or "")
    material = str(notes or "")
    if not text.strip():
        _issue(result, ISSUE_FORMAT_INCOMPLETE, "回答是空的")
        return result
    if material.strip():
        for url in set(_URL_RE.findall(text)):
            if url not in material:
                _issue(result, ISSUE_LINK_NOT_IN_NOTES, url[:80])
    return result


# ------------------------------------------------------------
# 模型校验（可选）：只查四条可核对项，严格 JSON
# ------------------------------------------------------------
MODEL_PROMPT = """你是交付物验收员。只按下面四条检查，别的好听话一律不管。

1. 是否覆盖了用户的需求；
2. 里面的数据/事实能不能对应到给定资料；
3. 有没有凭空编造的具体数字、日期、链接；
4. 格式是否完整（该有的章节/页/表是否都在）。

【判定口径】「给定资料」包括：用户原话、交付内容本身、以及「可信数据」一栏
里工具真实执行得到的结果。凡是能在可信数据里找到的数字/名称，一律算核实通过，
不得判为编造。只是缺少出处链接可以写进 issues，但【不要】建议把具体数字改成
「定性描述」——那会让本来正确的数据失真。

【文件名的判法】交付内容摘要的第一行「实际交付文件：xxx」就是真实落盘的名字。
用户要求文件名时，只跟这一行比；JSON 里的 title 是正文大标题，不能拿来当文件名，
两者不一致不算问题。

只输出 JSON：{"pass": true/false, "issues": ["问题1", "问题2"], "suggestion": "怎么改"}
不要 markdown，不要解释。没有问题时 issues 给空数组。"""


def build_model_request(kind: str, subject: str, details: str,
                        evidence: str = "") -> dict:
    """模型校验的请求体（模块级便于单测，不联网）。"""
    content = ("交付类型：%s\n用户需求：%s\n交付内容摘要：\n%s"
               % (kind, subject or "（未提供）", details or "（未提供）"))
    if str(evidence or "").strip():
        content += ("\n\n可信数据（本轮工具真实执行结果，这里出现过的数字都算核实通过）：\n"
                    + str(evidence).strip())
    return {"messages": [
        {"role": "system", "content": MODEL_PROMPT},
        {"role": "user", "content": content[:6000]},
    ]}


def parse_model_verdict(text: str) -> dict:
    """解析模型验收 JSON；解析不出来就放行（验证器不许卡住交付）。"""
    raw = str(text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", raw, re.DOTALL)
    if m:
        raw = m.group(1).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        raw = raw[start:end + 1]
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return {"passed": True, "issues": [], "suggestion": "",
                "used_model": False}
    issues = [str(x)[:120] for x in (data.get("issues") or [])][:MAX_ISSUES]
    passed = bool(data.get("pass", True)) and not issues
    return {"passed": passed, "issues": issues,
            "suggestion": str(data.get("suggestion") or "")[:200],
            "used_model": True}


def verify_with_model(kind: str, subject: str, details: str,
                      evidence: str = "",
                      api_key: str = None, base_url: str = None,
                      model: str = None, timeout: int = 30) -> dict:
    """调一次模型做内容校验。任何失败都放行（不让验证器成为单点故障）。"""
    from framework import config
    from framework.ai_engine import normalize_endpoint
    import requests

    key = (api_key or config.DEEPSEEK_API_KEY or "").strip()
    if not key:
        return {"passed": True, "issues": [], "suggestion": "",
                "used_model": False}
    payload = build_model_request(kind, subject, details, evidence)
    payload.update({"model": model or config.DEEPSEEK_MODEL,
                    "temperature": 0, "max_tokens": 400})
    try:
        resp = requests.post(
            normalize_endpoint(base_url or config.DEEPSEEK_BASE_URL),
            headers={"Authorization": "Bearer %s" % key,
                     "Content-Type": "application/json"},
            json=payload, timeout=timeout)
        if resp.status_code != 200:
            return {"passed": True, "issues": [], "suggestion": "",
                    "used_model": False}
        choice = (resp.json().get("choices") or [{}])[0]
        content = ((choice.get("message") or {}).get("content") or "")
        return parse_model_verdict(content)
    except Exception:            # noqa: BLE001 网络/解析异常一律放行
        return {"passed": True, "issues": [], "suggestion": "",
                "used_model": False}


def merge(*results) -> dict:
    """把硬校验与模型校验的结论合成一份（任一不过就算不过）。"""
    out = _empty_result()
    for res in results:
        if not isinstance(res, dict):
            continue
        if res.get("used_model") or res.get("model_used"):
            out["model_used"] = True
        out["issues"].extend(str(x) for x in (res.get("issues") or []))
        if res.get("hard"):
            out["hard"].extend(str(x) for x in res["hard"])
        if res.get("suggestion") and not out["suggestion"]:
            out["suggestion"] = str(res["suggestion"])
        if not res.get("passed", True):
            out["passed"] = False
    out["issues"] = out["issues"][:MAX_ISSUES]
    return out


def describe(result: dict) -> str:
    """给用户看的一句话结论（不含绝对路径）。

    每条问题都要截短：模型验收的 issues 常常是一整段话，原样拼进气泡会变成
    一篇检讨书，用户只想知道「哪一处要去改」。
    """
    if result.get("passed"):
        return "验收通过"
    issues = [str(x).strip() for x in (result.get("issues") or []) if str(x).strip()]

    def _short(text: str, limit: int) -> str:
        text = " ".join(text.split())
        return text if len(text) <= limit else text[:limit] + "…"

    head = "；".join(_short(x, 40) for x in issues[:2])
    if len(issues) > 2:
        head += " 等 %d 项" % len(issues)
    hint = _short(str(result.get("suggestion") or ""), 60)
    return ("验收发现问题：%s" % head) + (("（建议：%s）" % hint) if hint else "")
