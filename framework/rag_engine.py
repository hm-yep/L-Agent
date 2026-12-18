# -*- coding: utf-8 -*-
"""RAG 引擎：本地知识库（默认内置轻量索引，可选 Chroma + BGE）

两套后端，接口一致：

  * 内置轻量索引（默认）：纯标准库，字符二元组 + TF-IDF 余弦相似度，
    入库/检索都是毫秒级、不联网、不下载模型。装好就能用——用户点开
    「知识库」不该先等 pip 装依赖或下载几十 MB 的权重。
  * Chroma + BGE（可选）：装了 requirements-rag.txt 且嵌入模型已经
    缓存在本机时自动启用，召回更准。模型没缓存时**不会**主动下载，
    否则第一次提问又要等几分钟，等于又回到「不能马上就用」。
    想强制下载/强制用向量库：设 LINGLING_RAG_BACKEND=chroma；
    想强制用内置索引：设 LINGLING_RAG_BACKEND=local。

索引落在数据目录的 chroma/kb_index.json，与工作目录无关，打包版也一样。
"""

import json
import math
import os
import time

# 关闭 Chroma 遥测上报（必须在 import chromadb 之前设置）
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from framework.utils import app_data_dir, logger, text_terms

_DEFAULT_EMBED = "BAAI/bge-small-zh-v1.5"
_DEFAULT_CHUNK = 500
_DEFAULT_OVERLAP = 50
_DEFAULT_TOP_K = 3

FORMAT = "lingling-kb-index"


def _split_text(text: str, size: int = _DEFAULT_CHUNK,
                overlap: int = _DEFAULT_OVERLAP) -> list:
    """按段落优先切块，超长段落再按字数硬切（带重叠）。"""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks, buf = [], ""
    for para in text.splitlines():
        para = para.strip()
        if not para:
            continue
        if len(buf) + len(para) + 1 <= size:
            buf = (buf + "\n" + para) if buf else para
            continue
        if buf:
            chunks.append(buf)
        while len(para) > size:
            chunks.append(para[:size])
            para = para[size - overlap:]
        buf = para
    if buf:
        chunks.append(buf)
    return chunks


class _LocalIndex:
    """内置轻量索引：不依赖 torch / langchain / 网络。"""

    def __init__(self, persist_dir: str):
        self.persist_dir = persist_dir
        self.path = os.path.join(persist_dir, "kb_index.json")
        self.docs = []
        self._vectors = []
        self._df = {}
        self._load()

    # ---------------- 持久化 ----------------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            docs = data.get("docs") if isinstance(data, dict) else None
            self.docs = [d for d in (docs or [])
                         if isinstance(d, dict) and d.get("text")]
        except FileNotFoundError:
            self.docs = []
        except Exception as e:      # noqa: BLE001 坏文件按空库处理，不挡使用
            logger.warning(f"[RAG] 内置索引读取失败，按空库处理: {e}")
            self.docs = []
        self._rebuild()

    def _save(self):
        try:
            os.makedirs(self.persist_dir, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"format": FORMAT, "docs": self.docs}, f,
                          ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as e:
            logger.warning(f"[RAG] 内置索引保存失败: {e}")

    # ---------------- 向量化 ----------------
    def _rebuild(self):
        self._df = {}
        for doc in self.docs:
            for term in set(text_terms(doc.get("text", ""))):
                self._df[term] = self._df.get(term, 0) + 1
        self._vectors = [self._vector(text_terms(d.get("text", "")))
                         for d in self.docs]

    def _vector(self, terms: list) -> dict:
        counts = {}
        for term in terms:
            counts[term] = counts.get(term, 0) + 1
        if not counts:
            return {}
        total = max(1, len(self.docs))
        weighted = {
            term: count * (math.log((total + 1) / (self._df.get(term, 0) + 1)) + 1)
            for term, count in counts.items()
        }
        norm = math.sqrt(sum(v * v for v in weighted.values())) or 1.0
        return {term: v / norm for term, v in weighted.items()}

    # ---------------- 对外接口 ----------------
    def add_text(self, text: str, source: str = "manual") -> int:
        chunks = _split_text(text)
        if not chunks:
            return 0
        for i, chunk in enumerate(chunks):
            self.docs.append({"text": chunk,
                              "source": str(source or ""),
                              "chunk": str(i),
                              "ts": str(time.time())})
        self._rebuild()
        self._save()
        return len(chunks)

    def search(self, query: str, top_k: int = _DEFAULT_TOP_K) -> list:
        qv = self._vector(text_terms(query))
        if not qv or not self.docs:
            return []
        scored = []
        for i, dv in enumerate(self._vectors):
            if not dv:
                continue
            score = sum(w * dv.get(term, 0.0) for term, w in qv.items())
            if score > 0.01:
                scored.append((score, i))
        scored.sort(key=lambda x: (-x[0], x[1]))
        hits = []
        for score, i in scored[:max(1, int(top_k))]:
            doc = self.docs[i]
            hits.append({"content": doc.get("text", ""),
                         "source": doc.get("source", ""),
                         "chunk": doc.get("chunk", "0"),
                         "score": round(1.0 - score, 4)})
        return hits

    def count(self) -> int:
        return len(self.docs)

    def reset(self):
        self.docs = []
        self._rebuild()
        try:
            os.remove(self.path)
        except OSError:
            pass


def _model_cached(model_name: str) -> bool:
    """嵌入模型是否已经在本机缓存里（有缓存才用 Chroma，避免首次下载卡住）。"""
    try:
        from huggingface_hub import try_to_load_from_cache
        return try_to_load_from_cache(model_name, "config.json") is not None
    except Exception:      # noqa: BLE001 没装 huggingface_hub 就当没缓存
        return False


class RagEngine:
    """本地知识库：加文档、检索、拼上下文"""

    def __init__(self, persist_dir: str = None,
                 embed_model: str = _DEFAULT_EMBED,
                 collection: str = "lingling_kb"):
        self.persist_dir = persist_dir or os.path.join(app_data_dir(), "chroma")
        self.embed_model = embed_model
        self.collection = collection
        self._vs = None          # Chroma 向量库（可选后端）
        self._splitter = None    # 向量库用的分块器
        self._local = None       # 内置轻量索引

    def _ensure(self):
        """第一次用时才初始化：先试向量库，不可用就落回内置索引。"""
        if self._vs is not None or self._local is not None:
            return
        if not self._try_vector_backend():
            self._local = _LocalIndex(self.persist_dir)
            logger.info("[RAG] 内置轻量索引就绪（无需模型、无需联网）")

    def _try_vector_backend(self) -> bool:
        """装了向量库依赖且模型已缓存时才启用；否则返回 False。"""
        backend = os.environ.get("LINGLING_RAG_BACKEND", "auto").strip().lower()
        if backend == "local":
            return False
        try:
            from langchain_text_splitters import RecursiveCharacterTextSplitter
            from langchain_huggingface import HuggingFaceEmbeddings
            from langchain_chroma import Chroma
        except ImportError:
            return False        # 可选依赖没装：用内置索引，功能照样完整
        allow_download = backend == "chroma" or \
            os.environ.get("LINGLING_RAG_ALLOW_DOWNLOAD", "0") == "1"
        if not allow_download and not _model_cached(self.embed_model):
            logger.info("[RAG] 嵌入模型未缓存，先用内置索引（不主动下载）")
            return False
        try:
            os.makedirs(self.persist_dir, exist_ok=True)
            logger.info(f"[RAG] 加载嵌入模型 {self.embed_model}")
            embeddings = HuggingFaceEmbeddings(
                model_name=self.embed_model,
                model_kwargs={"device": "cpu"},
                encode_kwargs={"normalize_embeddings": True},
            )
            self._splitter = RecursiveCharacterTextSplitter(
                chunk_size=_DEFAULT_CHUNK,
                chunk_overlap=_DEFAULT_OVERLAP,
                separators=["\n\n", "\n", "。", "！", "？", "；", " ", ""],
            )
            self._vs = Chroma(
                collection_name=self.collection,
                embedding_function=embeddings,
                persist_directory=self.persist_dir,
            )
            logger.info("[RAG] 向量库已就绪")
            return True
        except Exception as e:      # noqa: BLE001 模型坏了也不能挡知识库
            logger.warning(f"[RAG] 向量库不可用，改用内置索引: {e}")
            self._vs = None
            self._splitter = None
            return False

    def add_text(self, text: str, source: str = "manual",
                 extra_meta: dict = None) -> int:
        self._ensure()
        if self._local is not None:
            return self._local.add_text(text, source)
        text = (text or "").strip()
        if not text:
            return 0
        chunks = self._splitter.split_text(text)
        if not chunks:
            return 0
        metadatas = []
        now = time.time()
        for i, _ in enumerate(chunks):
            # Chroma 1.x 要求 metadata 值只能是 str/int/float/bool，
            # 空 dict/空列表会被拒。全部转字符串最稳。
            meta = {"source": str(source or ""),
                    "chunk": str(i),
                    "ts": str(now)}
            if extra_meta:
                for k, v in extra_meta.items():
                    meta[str(k)] = str(v) if v is not None else ""
            metadatas.append(meta)
        self._vs.add_texts(texts=chunks, metadatas=metadatas)
        logger.info(f"[RAG] 新增 {len(chunks)} 块（来源：{source}）")
        return len(chunks)

    def add_file(self, path: str) -> int:
        from framework.doc_editor import extract_content
        ext = os.path.splitext(path)[1].lower()
        if ext in (".docx", ".pptx"):
            kind, spec = extract_content(path)
            if kind == "ppt":
                body = "\n".join(
                    f"【{s.get('title', '')}】" + "；".join(s.get("bullets", []))
                    for s in spec.get("slides", []))
            else:
                body = "\n".join(
                    f"【{s.get('heading', '')}】" + "；".join(s.get('paragraphs', []))
                    for s in spec.get("sections", []))
            text = body
        elif ext in (".txt", ".md", ".csv", ".json", ".log", ".py"):
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        elif ext == ".xlsx":
            from openpyxl import load_workbook
            wb = load_workbook(path, read_only=True, data_only=True)
            lines = []
            for ws in wb.worksheets:
                lines.append(f"【{ws.title}】")
                for row in list(ws.iter_rows(values_only=True))[:200]:
                    vals = [str(v) for v in row if v is not None]
                    if vals:
                        lines.append(" | ".join(vals))
            text = "\n".join(lines)
        else:
            raise ValueError(f"不支持的文档格式: {ext}")
        return self.add_text(text, source=os.path.basename(path))

    def search(self, query: str, top_k: int = _DEFAULT_TOP_K) -> list:
        self._ensure()
        query = (query or "").strip()
        if not query:
            return []
        if self._local is not None:
            return self._local.search(query, top_k)
        docs = self._vs.similarity_search_with_score(query, k=top_k)
        hits = []
        for doc, score in docs:
            hits.append({
                "content": doc.page_content,
                "source": str(doc.metadata.get("source", "")),
                "chunk": doc.metadata.get("chunk", "0"),
                "score": float(score),
            })
        return hits

    def format_context(self, hits: list, max_chars: int = 2000) -> str:
        if not hits:
            return ""
        parts = []
        used = 0
        for h in hits:
            piece = f"《{h['source']}》片段{h['chunk']}：{h['content']}"
            if used + len(piece) > max_chars:
                break
            parts.append(piece)
            used += len(piece)
        return "\n".join(parts)

    def count(self) -> int:
        self._ensure()
        if self._local is not None:
            return self._local.count()
        try:
            return self._vs._collection.count()
        except Exception:
            return -1

    def reset(self):
        self._ensure()
        if self._local is not None:
            self._local.reset()
            return
        try:
            self._vs._client.delete_collection(self.collection)
        except Exception as e:
            logger.warning(f"[RAG] 清空失败: {e}")
        self._vs = None
