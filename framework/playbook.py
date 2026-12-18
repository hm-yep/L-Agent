# -*- coding: utf-8 -*-
"""流程攻略本：把「折腾很久终于跑通」的过程压成可复用的步骤 + 坑。

为什么单独一层，而不是塞进已有的三处记忆：

- `skill_store` 存的是**我自己执行过的工具动作**，而且必须零模型调用可重放。
  用户配 ROS 环境是在终端里手敲命令、装包、改 bashrc，我一步都没执行，
  一个动作也抽不出来——那里放不进去。
- `evolve_memory` / `RuleStore` 存的是**教训**（别用太宽的搜索词、别撞读不出
  的路径），是行为约束，不是「这件事怎么做」的操作流程。
- 长期记忆（`memory.remember_fact`）存的是**事实**（我叫什么、常用哪个盘），
  不是步骤。

所以这里补的是第三类：**程序性记忆**。一条攻略 = 一个问题（怎么描述）+
去掉弯路后的正确步骤 + 踩过的坑（错误做法与症状）+ 适用前提。

三条设计红线（和项目其它模块保持一致的口径）：

1. **提炼只调一次模型，用的时候零调用。** 提炼发生在「曲折之后」，注入提示词
   只是拼字符串。下次遇到同类问题不会因为「回忆」再烧一次 token。
2. **不许编造命令。** 模型归纳时最爱补一句「顺便 apt install ...」。凡是步骤里
   的命令样片段（`sudo`/`apt`/`export`/反引号内容…）必须在原始对话里逐字出现过，
   否则整条拒收。宁可不记，也不要把幻觉写进长期记忆——它以后每次都会被注入。
3. **原文完整保留，但只落本机。** 命令、路径、报错原文照抄才有用（打码后的
   路径下次照抄就错）；文件写在 data/ 下，日志只记条数与长度，不写正文。
"""

import hashlib
import json
import os
import re
import threading
import time

from framework.utils import logger, text_terms

# ------------------------------------------------------------
# 提示词：提炼一次
# ------------------------------------------------------------
EXTRACT_PROMPT = (
    "你是「流程提炼器」。下面是一段真实的人机对话：用户遇到一个技术问题，"
    "来回折腾了很多次才解决。你要把**最终走通的那条路**压成一份可复用的攻略。\n"
    "规则（违反任何一条，这份攻略就会被丢弃）：\n"
    "1. steps 只写最终成功的路线，按执行顺序编号，一条一步，写清「在哪里做什么」。"
    "中间失败的尝试**不要**放进 steps，改写成 traps 里的一条「错误做法 + 症状」。\n"
    "2. 命令、包名、版本号、路径必须从对话原文逐字抄，不许改写、不许翻译、"
    "不许补充对话里没出现过的命令或版本号。抄不出来的细节就写「在终端执行」这种"
    "不含具体命令的说明，绝不猜。\n"
    "3. 合并重复的来回：用户问了三遍同一件事，只算一步。目标是让别人照着做能一次成功。\n"
    "4. traps 写「别做什么 → 会出什么错」，最多 6 条；没有就给空列表。\n"
    "5. 全部用中文，步骤里保留原文命令。keywords 给 3～8 个下次能用来认领这个问题的"
    "关键词（技术名、报错里的关键词、平台名）。\n"
    "只输出一个 JSON 对象，不要解释、不要代码块：\n"
    '{"title":"不超过30字的问题名","problem":"一两句话说什么情况下会遇到",'
    '"keywords":["ros","rosdep"],"preconditions":"适用前提，没有就空串",'
    '"steps":["1. xxx","2. xxx"],"traps":["别做 xxx，会 xxx"]}'
)

# 提炼输入上限：太长既费 token 又会让模型抓不住重点（后段才是答案）
_TRANSCRIPT_LIMIT = 6000
_TRANSCRIPT_MSG_LIMIT = 700

# 字段长度上限（超出截断，避免一条攻略把提示词预算吃光）
_TITLE_MAX = 30
_PROBLEM_MAX = 160
_KEYWORD_MAX = 8
_KEYWORD_LEN = 20
_STEP_MAX = 240
_TRAP_MAX = 160
_MAX_STEPS = 12
_MAX_TRAPS = 6
_PRECONDITION_MAX = 200

# 命令样片段：这些开头的行/片段必须能在原文里找到
_CMD_HEADS = (
    "sudo", "apt", "apt-get", "pip", "pip3", "conda", "brew", "npm", "npx",
    "yarn", "pnpm", "git", "cd", "mkdir", "rm", "cp", "mv", "ln", "chmod",
    "chown", "export", "source", ".", "echo", "cat", "vim", "nano", "wget",
    "curl", "docker", "systemctl", "make", "cmake", "colcon", "ros2", "rosdep",
    "python", "python3", "pipenv", "poetry", "snap", "add-apt-repository",
    "gedit", "bash", "sh", "sed", "grep", "tar", "unzip", "dpkg",
)

# 停用词：只用来过滤「帮我/一下/怎么」这类不具区分度的二元组。
# 也收了一批「哪个技术话题都会出现」的泛词：否则「配置/环境/安装」会让
# 一条 ROS 攻略去认领「配置打印机」这种完全无关的活。
_STOP_TERMS = frozenset({
    "帮我", "一下", "怎么", "什么", "如何", "可以", "现在", "今天", "这个",
    "那个", "我们", "我的", "你的", "有没", "没有", "是不", "不是", "还是",
    "就是", "然后", "因为", "所以", "但是", "如果", "应该", "需要", "能不",
    "问题", "情况", "东西", "事情", "麻烦", "谢谢", "请问",
    "配置", "环境", "安装", "设置", "使用", "运行", "步骤", "方法", "教程",
    "工具", "软件", "解决", "处理", "进行", "出现", "导致", "一些", "一个",
    "时候", "之后", "以后", "之前", "里面", "这里", "那里", "好像",
})

# 用户话里的成功/失败信号：ROS 这类手动操作，成功与否只有用户自己说
_SUCCESS_WORDS = (
    "成功了", "跑通了", "跑起来", "能用了", "好了", "成了", "可以了", "搞定",
    "解决了", "终于", "通了", "正常了", "感谢", "谢谢", "works", "worked",
    "fixed", "solved",
)
_FAILURE_WORDS = (
    "不行", "报错", "失败", "没用", "还是不对", "不对", "错", "报错信息",
    "error", "failed", "fail", "又挂", "崩溃", "闪退", "无响应", "卡住",
    "找不到", "冲突", "不生效", "起不来", "连不上",
)

# 问用户是否记攻略的触发门槛（都是「够了才问」，宁可漏问也不烦人）
_STRUGGLE_FAILURES = 3        # 累计失败步数
_STRUGGLE_TURNS = 2           # 至少跨几轮（单轮内的小失败不算曲折）
_ASK_COOLDOWN = 900           # 同一话题多久内不再问（秒）

ASK_TEXT = ("这轮折腾了不少才走通。要不要我把过程整理成攻略记下来？"
            "下次遇到同类问题我直接按这条路带你走，不再绕。回「记」我就存，"
            "回「不用」就算了。")


# ------------------------------------------------------------
# 纯函数：归一化 / 词项 / 打分
# ------------------------------------------------------------
_TOKEN_SPLIT = re.compile(r"[\s，。！？、,.!?；;:：“”\"'（）()\[\]【】<>《》/\\|]+")


def norm(text) -> str:
    """比对用的归一化：去空白与标点、转小写（保留字母数字与汉字）。"""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(text or "").lower())


def _clip(text, limit: int) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    return s[:limit] if len(s) > limit else s


def _strip_number(text: str) -> str:
    """去掉步骤前面的「1. / 1、/ (1) / - 」编号：编号由渲染时统一加。"""
    return re.sub(r"^\s*(?:\(?\d{1,2}[).、]|[-·•*])\s*", "", str(text or "")).strip()


def keywords_of(text: str, extra=None) -> list:
    """从标题/问题描述里抽关键词，用于下次认领同类问题。

    只保留有区分度的词：英文按词（ros/ubuntu/apt），中文取 2～4 字片段。
    这里刻意不追求「精确分词」——召回只要不漏，排序由 score() 决定。
    """
    out = []

    def push(word):
        w = str(word or "").strip().lower()
        if len(w) < 2 or len(w) > _KEYWORD_LEN:
            return
        if re.fullmatch(r"[0-9._+\-]+", w):   # 纯数字/版本碎片没有区分度
            return
        if w in _STOP_TERMS or any(w == x for x in out):
            return
        out.append(w)

    for item in (extra or []):
        push(item)
    raw = str(text or "")
    for token in _TOKEN_SPLIT.split(raw):
        token = token.strip().lower()
        if not token:
            continue
        # 纯数字/版本碎片（22.04 里的 22、04）对认领问题毫无区分度，还会
        # 把「2026 年的报告」这种无关的话误判成命中。
        if re.fullmatch(r"[0-9._+\\-]+", token):
            continue
        if re.fullmatch(r"[a-z0-9._+\\-]{2,20}", token):
            push(token)
            continue
        cjk = "".join(re.findall(r"[\u4e00-\u9fff]+", token))
        if len(cjk) >= 2:
            push(cjk[:6])
            # 长串再补一个头部片段，「环境变量配置」也能被「环境」认出来
            if len(cjk) > 4:
                push(cjk[2:6])
    return out[:_KEYWORD_MAX]


def _doc_terms(playbook: dict) -> set:
    """一条攻略的检索词集合：关键词权重最高，标题与问题描述补充。"""
    parts = list(playbook.get("keywords") or [])
    parts.append(playbook.get("title") or "")
    parts.append(playbook.get("problem") or "")
    terms = set()
    for part in parts:
        for t in text_terms(str(part)):
            if t not in _STOP_TERMS:
                terms.add(t)
    return terms


def score(playbook: dict, user_text: str) -> float:
    """这条攻略跟这句话有多对得上 → 0.0 ~ 1.0。

    判据刻意简单（可复现、零模型）：
        命中词数 / min(这句话的词数, 12)
    再要求命中词里至少有 2 个、且至少一个「特征词」（关键词表里的原词）。
    只靠二元组重合会把「配置」这种泛词算成命中，所以加了特征词这一道。
    """
    pb = playbook if isinstance(playbook, dict) else {}
    q_terms = {t for t in text_terms(str(user_text or ""))
               if t not in _STOP_TERMS}
    if not q_terms:
        return 0.0
    doc = _doc_terms(pb)
    if not doc:
        return 0.0
    inter = q_terms & doc
    if len(inter) < 2:
        return 0.0
    strong = {norm(k) for k in (pb.get("keywords") or []) if norm(k)}
    hit_strong = any(t in strong or any(s.startswith(t) or t.startswith(s)
                                        for s in strong if len(s) >= 2)
                     for t in inter)
    if not hit_strong:
        return 0.0
    return round(len(inter) / min(len(q_terms), 12), 4)


# ------------------------------------------------------------
# 纯函数：命令校验（防编造）
# ------------------------------------------------------------
_BACKTICK = re.compile(r"`([^`]{2,200})`")


def command_spans_detailed(step: str) -> tuple:
    """一个步骤里的命令片段 → (反引号片段, 命令词开头的片段)。

    分开是因为两者可信度不同：反引号是模型**明确标注**为命令的东西，必须
    逐字出现在原文里；「命令词开头」这条规则会误伤自然叙述（「打开终端执行
    sudo 相关的命令」），只能做占比校验。
    """
    text = str(step or "")
    strong = []
    for m in _BACKTICK.finditer(text):
        piece = m.group(1).strip()
        if piece and piece not in strong:
            strong.append(piece)
    weak = []
    for raw in _TOKEN_SPLIT.split(text):
        piece = raw.strip().lstrip("$").strip()
        if not piece:
            continue
        head = piece.split()[0].lower().strip("：:，,")
        if head in _CMD_HEADS and len(piece) >= 3 and piece not in weak:
            weak.append(piece)
    return strong, weak


def command_spans(step: str) -> list:
    """一个步骤里所有像命令的片段（用于展示/调试）。"""
    strong, weak = command_spans_detailed(step)
    return strong + [w for w in weak if w not in strong]


def verify_steps(steps, transcript: str) -> tuple:
    """核对步骤里的命令是否真的在对话原文里出现过。

    返回 (可疑片段, 反引号里的可疑片段, 检查数)。
    「出现过」用去空白去标点后的子串比对：用户把命令分两行贴、模型合并成
    一行都能对上；而模型自己编的命令（换了版本号、加了没提过的包）对不上。
    """
    hay = norm(transcript)
    suspects, strong_suspects, checked = [], [], 0
    for step in (steps or []):
        strong, weak = command_spans_detailed(step)
        for span in strong + weak:
            key = norm(span)
            if len(key) < 3:
                continue
            checked += 1
            if key in hay:
                continue
            suspects.append(_clip(span, 60))
            if span in strong:
                strong_suspects.append(_clip(span, 60))
    return suspects, strong_suspects, checked


# ------------------------------------------------------------
# 纯函数：草案解析与清洗
# ------------------------------------------------------------
def parse_extraction(raw) -> dict:
    """从模型回复里抠出 JSON 草案；抠不出就返回 None（不猜、不补）。"""
    text = str(raw or "").strip()
    if not text:
        return None
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(text[start:end + 1])
    except (ValueError, TypeError):
        return None
    return obj if isinstance(obj, dict) else None


def clean_draft(draft, transcript: str,
                verify_commands: bool = True) -> tuple:
    """把模型草案洗成能落盘的攻略 → (攻略 dict, 空串) 或 (None, 拒收原因)。

    清洗验收顺序写在代码里，和文档口径一致：
    字段限长 → 步骤去编号去重 → 命令回原文核对 → 条数门槛。
    """
    if not isinstance(draft, dict):
        return None, "模型返回的不是 JSON 对象"

    steps = []
    for raw in (draft.get("steps") or []):
        step = _clip(_strip_number(raw), _STEP_MAX)
        if step and norm(step) and step not in steps:
            steps.append(step)
    if len(steps) < 2:
        return None, "有效步骤少于 2 步，说明这次没有成形的方法"

    suspects, strong_suspects, checked = verify_steps(steps, transcript) \
        if verify_commands else ([], [], 0)
    # 反引号里的命令必须逐字出现：那是模型明确标成「让用户敲这个」的东西，
    # 编一条进去比不记更糟——以后每轮都会被注入，还会被当成「上次验证过的做法」。
    if strong_suspects:
        return None, ("步骤里的命令在对话里找不到，怕是编的（例如：%s）"
                      % strong_suspects[0])
    # 没打反引号、只是以 sudo/apt 开头的片段，允许少量对不上（模型会压缩
    # 措辞），但超过三分之一就说明整段是拼出来的。
    if checked and len(suspects) * 3 > checked:
        return None, ("有 %d 处命令在对话里找不到，怕是编的（例如：%s）"
                      % (len(suspects), suspects[0]))

    traps = []
    for raw in (draft.get("traps") or []):
        trap = _clip(_strip_number(raw), _TRAP_MAX)
        if trap and norm(trap) and trap not in traps:
            traps.append(trap)

    title = _clip(draft.get("title"), _TITLE_MAX)
    problem = _clip(draft.get("problem"), _PROBLEM_MAX)
    if not title:
        title = _clip(problem or steps[0], _TITLE_MAX)
    if not title:
        return None, "模型没给出问题名，也没法从步骤里推出来"

    keywords = keywords_of(title + " " + problem,
                           draft.get("keywords") or [])
    if not keywords:
        return None, "抽不出关键词，下次没法认领同类问题"

    return {
        "title": title,
        "problem": problem,
        "keywords": keywords[:_KEYWORD_MAX],
        "preconditions": _clip(draft.get("preconditions"),
                               _PRECONDITION_MAX),
        "steps": steps[:_MAX_STEPS],
        "traps": traps[:_MAX_TRAPS],
    }, ""


def format_transcript(pairs, limit: int = _TRANSCRIPT_LIMIT) -> str:
    """把最近的对话压成提炼输入：越靠后越接近「最终走通」的那一步。

    从最新往前取、取满预算再反转，保证截断发生在最老的闲聊上，而不是
    砍掉真正的解决方案。单条过长时保留开头（命令通常在开头）。
    """
    rows = []
    for pair in reversed(list(pairs or [])):
        try:
            role, text = pair
        except (TypeError, ValueError):
            continue
        role = str(role or "").strip().lower()
        body = re.sub(r"\s+", " ", str(text or "")).strip()
        if not body:
            continue
        if role not in ("user", "assistant"):
            continue
        who = "用户" if role == "user" else "凌零"
        rows.append(f"{who}：{body[:_TRANSCRIPT_MSG_LIMIT]}")
        if sum(len(r) + 1 for r in rows) >= limit:
            break
    rows.reverse()
    return "\n".join(rows)[-limit:]


def signature(playbook: dict) -> str:
    """同一条攻略的身份：标题归一化后相同即视为同一件事（不同说法合并）。"""
    raw = norm(playbook.get("title"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _confidence(successes, failures) -> float:
    """与 evolution 同一公式：Beta(1,1) 后验均值，恒在 (0,1)。"""
    try:
        s, f = max(0, int(successes or 0)), max(0, int(failures or 0))
    except (TypeError, ValueError):
        s, f = 0, 0
    return round((1 + s) / (2 + s + f), 4)


# ------------------------------------------------------------
# 曲折检测：什么时候值得问一句「要记成攻略吗」
# ------------------------------------------------------------
def user_signal(text: str) -> str:
    """这句话里有没有「成了」/「还是不行」的信号 → "success"/"failure"/""。

    失败优先：用户常说「不行，不过这次报错变了」，那仍然算没解决。
    """
    low = str(text or "").lower()
    if any(w in low for w in _FAILURE_WORDS):
        return "failure"
    if any(w in low for w in _SUCCESS_WORDS):
        return "success"
    return ""


class SessionWatch:
    """会话级曲折计数器（只在内存里，不落盘、不进提示词）。

    为什么按「会话」而不是「单轮」：用户配 ROS 是来回十几轮的事，失败散在
    各轮里；只看单轮的话每轮都只有一两次失败，永远攒不到门槛。

    只问一次：同一话题在冷却期内不再问。问多了比不问更烦人。
    """

    def __init__(self, cooldown: float = _ASK_COOLDOWN):
        self.cooldown = float(cooldown)
        self.failures = 0          # 累计失败步数（动作失败 + 用户说不行）
        self.turns = 0             # 累计讨论轮数
        self.success = False       # 是否出现过「成了/跑通了」这类信号
        self._asked = {}           # topic → 上次问的时间
        self._topic = ""

    def reset(self):
        self.failures = 0
        self.turns = 0
        self.success = False
        self._topic = ""

    def note_user_text(self, text: str):
        """从用户这句话里读成功/失败信号（手动操作时这是唯一的信息源）。"""
        sig = user_signal(text)
        if sig == "failure":
            self.failures += 1
        elif sig == "success":
            self.success = True

    def note_actions(self, failed_steps: int):
        """本轮工具动作失败了几步。"""
        if failed_steps > 0:
            self.failures += int(failed_steps)

    def note_turn(self, text: str = ""):
        self.turns += 1
        if not self._topic:
            words = keywords_of(text)
            if words:
                self._topic = words[0]

    def should_offer(self, now=None, min_failures=_STRUGGLE_FAILURES,
                     min_turns=_STRUGGLE_TURNS) -> bool:
        """曲折够了才提议：失败步数够 + 跨轮 + 见到成功信号。"""
        if not (self.failures >= int(min_failures)
                and self.turns >= int(min_turns)
                and self.success):
            return False
        topic = self._topic or "-"
        last = self._asked.get(topic, 0.0)
        cur = time.time() if now is None else float(now)
        if cur - last < self.cooldown:
            return False
        self._asked[topic] = cur
        return True


# ------------------------------------------------------------
# 存储
# ------------------------------------------------------------
class PlaybookStore:
    """攻略的持久化与召回（JSON，原子写，路径可注入）。

    坏文件不炸主程序：读不出就当没有；写不下只记日志、返回 False。
    """

    def __init__(self, path: str = None):
        if path:
            self.path = str(path)
        else:
            from framework.utils import app_data_dir
            self.path = os.path.join(app_data_dir(), "playbooks.json")
        self._lock = threading.RLock()

    # ---------- 底层 ----------
    @staticmethod
    def _empty() -> dict:
        return {"schema": 1, "items": []}

    def _read(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return self._empty()
        if not isinstance(data, dict):
            return self._empty()
        items = data.get("items")
        if not isinstance(items, list):
            return self._empty()
        return {"schema": 1,
                "items": [i for i in items if isinstance(i, dict) and i.get("title")]}

    def _write(self, data: dict) -> bool:
        try:
            parent = os.path.dirname(os.path.abspath(self.path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            from framework.utils import safe_replace
            safe_replace(tmp, self.path)
            return True
        except OSError as e:
            logger.warning(f"[Playbook] 攻略存不下去: {e}")
            return False

    def _max_items(self) -> int:
        from framework import config
        try:
            return max(1, int(getattr(config, "PLAYBOOK_MAX", 20)))
        except (TypeError, ValueError):
            return 20

    # ---------- 查询 ----------
    def all(self) -> list:
        with self._lock:
            items = self._read()["items"]
        items.sort(key=lambda i: (-float(i.get("updated_at") or 0)))
        return [dict(i) for i in items]

    def get(self, pid: str):
        with self._lock:
            for item in self._read()["items"]:
                if str(item.get("id")) == str(pid):
                    return dict(item)
        return None

    def find_by_title(self, title: str):
        sig = signature({"title": title})
        with self._lock:
            for item in self._read()["items"]:
                if signature(item) == sig:
                    return dict(item)
        return None

    def match(self, user_text: str, limit: int = 2) -> list:
        """召回与这句话最对得上的攻略（只取启用的、过阈值的）。"""
        from framework import config
        try:
            floor = float(getattr(config, "PLAYBOOK_MIN_SCORE", 0.34))
        except (TypeError, ValueError):
            floor = 0.34
        scored = []
        for item in self.all():
            if not item.get("enabled", True):
                continue
            s = score(item, user_text)
            if s >= floor:
                scored.append((s, item))
        scored.sort(key=lambda x: (-x[0], -float(x[1].get("uses") or 0),
                                   str(x[1].get("id") or "")))
        return [dict(item, score=s) for s, item in scored[:max(1, int(limit))]]

    def stats(self) -> dict:
        items = self.all()
        return {
            "total": len(items),
            "enabled": len([i for i in items if i.get("enabled", True)]),
            "uses": sum(int(i.get("uses") or 0) for i in items),
            "steps": sum(len(i.get("steps") or []) for i in items),
            "traps": sum(len(i.get("traps") or []) for i in items),
        }

    # ---------- 写入 ----------
    def add(self, draft: dict, source: str = "", verified: bool = True) -> tuple:
        """存一条攻略 → (条目, 是否合并进了已有条目)；拒收返回 (None, False)。"""
        clean, why = clean_draft(draft, source)
        if clean is None:
            return None, False
        with self._lock:
            data = self._read()
            sig = signature(clean)
            now = time.time()
            for item in data["items"]:
                if signature(item) != sig:
                    continue
                # 同一件事又折腾了一遍：步骤取新的（新的一定是最近走通的），
                # 坑取并集（旧的坑依然成立），次数累加，不新增一条。
                merged_traps = list(dict.fromkeys(
                    list(item.get("traps") or []) + clean["traps"]))
                item.update({
                    "problem": clean["problem"] or item.get("problem", ""),
                    "keywords": list(dict.fromkeys(
                        list(item.get("keywords") or []) + clean["keywords"]))[:_KEYWORD_MAX],
                    "preconditions": (clean["preconditions"]
                                      or item.get("preconditions", "")),
                    "steps": clean["steps"],
                    "traps": merged_traps[:6],
                    "verified": bool(verified) or bool(item.get("verified")),
                    "updated_at": now,
                })
                self._write(data)
                logger.info(f"[Playbook] 攻略已更新: {len(clean['steps'])} 步")
                return dict(item), True

            item = {
                "id": "pb-" + hashlib.sha256(
                    (sig + str(now)).encode("utf-8")).hexdigest()[:12],
                "title": clean["title"],
                "problem": clean["problem"],
                "keywords": clean["keywords"],
                "preconditions": clean["preconditions"],
                "steps": clean["steps"],
                "traps": clean["traps"],
                "verified": bool(verified),
                "source": _clip(source, 4000),
                "uses": 0,
                "successes": 0,
                "failures": 0,
                "confidence": _confidence(0, 0),
                "enabled": True,
                "disabled_reason": "",
                "created_at": now,
                "updated_at": now,
            }
            data["items"].append(item)
            self._cap(data)
            self._write(data)
            logger.info(f"[Playbook] 记下攻略: {len(item['steps'])} 步、"
                        f"{len(item['traps'])} 个坑")
            return dict(item), False

    def record_use(self, pid: str, ok: bool = True) -> dict:
        """记一次使用成效；连续失败且从未成功过 → 停用。"""
        with self._lock:
            data = self._read()
            for item in data["items"]:
                if str(item.get("id")) != str(pid):
                    continue
                item["uses"] = int(item.get("uses") or 0) + 1
                if ok:
                    item["successes"] = int(item.get("successes") or 0) + 1
                else:
                    item["failures"] = int(item.get("failures") or 0) + 1
                item["confidence"] = _confidence(item.get("successes"),
                                                 item.get("failures"))
                item["updated_at"] = time.time()
                if int(item.get("failures") or 0) >= 3 \
                        and int(item.get("successes") or 0) == 0:
                    item["enabled"] = False
                    item["disabled_reason"] = "用过三次都没成，已停用"
                self._write(data)
                return dict(item)
        return {}

    def remove(self, pid: str) -> bool:
        with self._lock:
            data = self._read()
            keep = [i for i in data["items"] if str(i.get("id")) != str(pid)]
            if len(keep) == len(data["items"]):
                return False
            data["items"] = keep
            self._write(data)
            return True

    def clear(self):
        with self._lock:
            self._write(self._empty())

    def restore(self, items) -> int:
        """把别处导出的攻略并进来，返回新增条数（同标题只补缺、不覆盖统计）。"""
        added = 0
        for raw in (items or []):
            if not isinstance(raw, dict):
                continue
            clean, _why = clean_draft(
                raw, raw.get("source") or "",
                verify_commands=False)   # 导出文件里的条目入库时已校验过
            if clean is None:
                continue
            with self._lock:
                data = self._read()
                sig = signature(clean)
                if any(signature(i) == sig for i in data["items"]):
                    continue
                now = time.time()
                data["items"].append(dict(clean, **{
                    "id": "pb-" + hashlib.sha256(
                        (sig + str(now)).encode("utf-8")).hexdigest()[:12],
                    "verified": bool(raw.get("verified", False)),
                    "source": _clip(raw.get("source"), 4000),
                    "uses": int(raw.get("uses") or 0),
                    "successes": int(raw.get("successes") or 0),
                    "failures": int(raw.get("failures") or 0),
                    "confidence": _confidence(raw.get("successes"),
                                              raw.get("failures")),
                    "enabled": bool(raw.get("enabled", True)),
                    "disabled_reason": str(raw.get("disabled_reason") or ""),
                    "created_at": now,
                    "updated_at": now,
                }))
                self._cap(data)
                self._write(data)
                added += 1
        return added

    def _cap(self, data: dict):
        max_n = self._max_items()
        if len(data["items"]) <= max_n:
            return
        data["items"].sort(
            key=lambda i: (int(i.get("uses") or 0),
                           float(i.get("updated_at") or 0)))
        data["items"] = data["items"][-max_n:]

    # ---------- 提示词 ----------
    def as_prompt(self, hits, max_chars: int = None) -> str:
        """召回的攻略 → 提示词块（【已有攻略】）。

        只注入命中的那 1～2 条：全量注入既贵又会让模型把不相干的老经验
        硬套到当前问题上。没有命中时调用方不会拼这个块。
        """
        from framework import config
        budget = int(max_chars if max_chars is not None
                     else getattr(config, "PLAYBOOK_MAX_CHARS", 900))
        rows = [i for i in (hits or []) if isinstance(i, dict)]
        if not rows:
            return ""
        lines = ["【已有攻略】下面是我陪这个用户实际解决过的同类问题，"
                 "步骤已经去掉弯路。先按它来，别再从头试错："]
        used = len(lines[0])
        stop = False
        for item in rows:
            if stop:
                break
            block = [f"■ {item.get('title') or '同类问题'}"]
            if item.get("problem"):
                block.append(f"  什么情况：{item['problem']}")
            if item.get("preconditions"):
                block.append(f"  前提：{item['preconditions']}")
            steps = [str(s) for s in (item.get("steps") or [])][:10]
            if steps:
                block.append("  步骤：")
                block.extend(f"    {i}. {s}" for i, s in enumerate(steps, 1))
            traps = [str(t) for t in (item.get("traps") or [])][:5]
            if traps:
                block.append("  坑（别这样做）：")
                block.extend(f"    - {t}" for t in traps)
            # 逐行装：预算不够就停在当前块中间，宁可少说几步，也不许
            # 把一条攻略整段塞进提示词、把别的内容都挤掉。
            for line in block:
                if used + len(line) + 1 > budget and len(lines) > 1:
                    stop = True
                    break
                lines.append(line)
                used += len(line) + 1
        lines.append("回答时按这些步骤给具体命令，并主动提醒上面那些坑；"
                     "如果当前情况和攻略的前提不一致，说明哪里不同再给方案。")
        return "\n".join(lines)


def describe(item: dict, limit: int = 120) -> str:
    """给界面/气泡的一句摘要（不含绝对路径）。"""
    item = item if isinstance(item, dict) else {}
    steps = len(item.get("steps") or [])
    traps = len(item.get("traps") or [])
    head = item.get("title") or "攻略"
    tail = f"{steps} 步"
    if traps:
        tail += f"、{traps} 个坑"
    if item.get("uses"):
        tail += f"，用过 {int(item['uses'])} 次"
    return _clip(f"{head}（{tail}）", limit)
