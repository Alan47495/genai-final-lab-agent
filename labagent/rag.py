"""search_rules()：把 HW7 的安全守則 FAISS 向量庫包成 Agent 可以呼叫的工具。

- 向量庫來自 HW7 RAG01 匯出的 rag-data.zip（35 節守則、EmbeddingGemma 2、IndexFlatIP）。
- 載入時沿用 HW7 RAG02 的檢查：模型版本、查詢前綴、檔案雜湊、文件數與維度。
- 保底：embedding 模型載不起來（沒網路、記憶體不足）時，改用關鍵字比對，並在結果標示 mode="keyword"。
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import tempfile
import urllib.request
import zipfile
from pathlib import Path

RAG_DATA_URL = "https://raw.githubusercontent.com/Alan47495/genai-hw7-lab-safety-rag/main/rag-data.zip"
REQUIRED = {"index.faiss", "documents.json", "index_doc_ids.json", "config.json"}


class RuleBase:
    def __init__(self, documents, config, index=None, model=None, index_doc_ids=None):
        self.documents = documents
        self.by_id = {d["doc_id"]: d for d in documents}
        self.config = config
        self.index = index
        self.model = model
        self.index_doc_ids = index_doc_ids or [d["doc_id"] for d in documents]
        self.mode = "vector" if (index is not None and model is not None) else "keyword"

    # -------------------------------------------------------------- 檢索
    def search(self, query: str, top_k: int = 3) -> list[dict]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("查詢不能是空白。")
        top_k = max(1, min(int(top_k), 5))
        if self.mode == "vector":
            return self._vector_search(query.strip(), top_k)
        return self._keyword_search(query.strip(), top_k)

    def _vector_search(self, query, top_k):
        import faiss
        import numpy as np
        text = self.config["query_template"].format(question=query)
        vec = self.model.encode([text], prompt=self.config.get("encode_prompt", ""), convert_to_numpy=True,
                                normalize_embeddings=True, show_progress_bar=False)
        vec = np.ascontiguousarray(vec, dtype=np.float32)
        faiss.normalize_L2(vec)
        scores, positions = self.index.search(vec, top_k)
        return [self._hit(self.by_id[self.index_doc_ids[int(p)]], float(s))
                for p, s in zip(positions[0], scores[0]) if p >= 0]

    def _keyword_search(self, query, top_k):
        terms = _terms(query)
        scored = []
        for d in self.documents:
            body = d["metadata"].get("title", "") + d["text"]
            score = sum(len(t) for t in terms if t in body)
            scored.append((score, d))
        scored.sort(key=lambda x: -x[0])
        return [self._hit(d, float(s)) for s, d in scored[:top_k] if s > 0]

    @staticmethod
    def _hit(doc, score):
        md = doc["metadata"]
        return {"doc_id": doc["doc_id"], "title": md.get("title", ""), "section": md.get("section", ""),
                "pages": md.get("pages", ""), "score": round(score, 4), "text": doc["text"]}


def _terms(query: str) -> list[str]:
    """關鍵字保底：英文詞 + 中文 2～4 字片段。"""
    words = re.findall(r"[A-Za-z][A-Za-z0-9\-]+", query)
    zh = "".join(re.findall(r"[一-鿿]+", query))
    grams = {zh[i:i + n] for n in (2, 3, 4) for i in range(len(zh) - n + 1)}
    return [w.lower() for w in words] + sorted(grams)


# ------------------------------------------------------------------ 載入

def _download(url: str, timeout=60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _extract(zip_bytes: bytes) -> Path:
    out = Path(tempfile.mkdtemp(prefix="rules_"))
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = z.namelist()
        for name in REQUIRED:
            if names.count(name) != 1:
                raise ValueError(f"rag-data.zip 缺少或重複 {name}。")
            (out / name).write_bytes(z.read(name))
    return out


def load_rule_base(source: str = RAG_DATA_URL, use_embeddings: bool = True, device: str | None = None,
                   log=print) -> RuleBase:
    """source 可以是網址或本機 zip 路徑。use_embeddings=False 直接用關鍵字保底（測試用）。"""
    raw = Path(source).read_bytes() if Path(source).exists() else _download(source)
    kb = _extract(raw)
    config = json.loads((kb / "config.json").read_text(encoding="utf-8"))
    for name in ["index.faiss", "documents.json", "index_doc_ids.json"]:
        if hashlib.sha256((kb / name).read_bytes()).hexdigest() != config["file_sha256"][name]:
            raise ValueError(f"{name} 雜湊不符，請重新下載 rag-data.zip。")
    documents = json.loads((kb / "documents.json").read_text(encoding="utf-8"))
    ids = json.loads((kb / "index_doc_ids.json").read_text(encoding="utf-8"))
    if len(documents) != config["document_count"] or set(ids) != {d["doc_id"] for d in documents}:
        raise ValueError("文件數或編號對照不一致。")
    if not use_embeddings:
        log(f"📚 守則 {len(documents)} 節已載入（關鍵字模式）")
        return RuleBase(documents, config)
    try:
        import faiss
        import torch
        from sentence_transformers import SentenceTransformer
        device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        index = faiss.read_index(str(kb / "index.faiss"))
        model = SentenceTransformer(
            config["model_id"], revision=config["model_revision"], token=False, device=device,
            config_kwargs=config["model_config_kwargs"],
            model_kwargs={"dtype": torch.float32, "attn_implementation": "eager"})
        dim_fn = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
        if index.d != config["dimension"] or dim_fn() != config["dimension"]:
            raise ValueError("向量維度不一致")
        model.max_seq_length = config["max_seq_length"]
        log(f"📚 守則 {len(documents)} 節已載入（向量檢索，{config['model_id']}，{device}）")
        return RuleBase(documents, config, index=index, model=model, index_doc_ids=ids)
    except Exception as exc:  # 保底：不讓整個 Agent 因為 embedding 模型掛掉
        log(f"⚠️ embedding 模型載入失敗（{type(exc).__name__}），改用關鍵字檢索。")
        return RuleBase(documents, config)
