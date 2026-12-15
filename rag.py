"""Knowledge base (RAG) for the AI agent: documents -> chunks -> hybrid search -> rerank.

Search = BM25 keywords (good for names, prices, codes) + dense vectors (bge-m3, meaning in
Bangla/English), fused with Reciprocal Rank Fusion, then a cross-encoder reranker
(bge-reranker-v2-m3) picks the best few chunks.

Embeddings and the reranker run on the AI server (gpu_server/ai_server.py: /embed, /rerank).
If that server is down, search still works with keywords only, so calls never break.
"""
from __future__ import annotations

import base64
import io
import json
import math
import re
import threading
import time
import unicodedata
import urllib.request
from collections import Counter

import numpy as np

import db

DEFAULT_KB = "default"
CHUNK_CHARS = 450          # ~100-130 tokens of Bangla: one fact group per chunk, fast to rerank on CPU
CHUNK_OVERLAP = 80
CANDIDATES = 10            # fused candidates sent to the reranker (Knowledge page test)
CALL_CANDIDATES = 4        # during live calls: bge-reranker on CPU costs ~0.15 s per passage
MIN_RERANK_SCORE = 0.02    # below this a chunk is treated as unrelated

# ---------------------------------------------------------------------------
# Reading files
# ---------------------------------------------------------------------------

SUPPORTED = (".txt", ".md", ".csv", ".pdf", ".docx")


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    if name.endswith(".docx"):
        import docx
        document = docx.Document(io.BytesIO(data))
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:                       # tables (price lists, schedules) row by row
            for row in table.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        return "\n".join(parts)
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

_SENT_SPLIT = re.compile(r"(?<=[।!?\.])\s+|\n")


MIN_CHUNK = 120            # paragraphs shorter than this are merged with the next one


def _split_long(para: str, size: int, overlap: int) -> list[str]:
    """A paragraph longer than `size`: pack whole sentences, repeating the last sentence as overlap."""
    sents = [s.strip() for s in _SENT_SPLIT.split(para) if s.strip()]
    out: list[str] = []
    cur: list[str] = []
    for sent in sents:
        while len(sent) > size:                          # one huge "sentence" (a table row dump)
            out.append(sent[:size])
            sent = sent[size - overlap:]
        if cur and len(" ".join(cur)) + 1 + len(sent) > size:
            out.append(" ".join(cur))
            cur = [cur[-1]] if len(cur[-1]) <= overlap * 2 else []
        cur.append(sent)
    if cur:
        out.append(" ".join(cur))
    return out


def chunk_text(text: str, size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Chunks that follow the document's own structure.

    Business documents are written one fact group per paragraph (one doctor, one policy, one price
    list), so a paragraph is kept whole: chunks never start or end in the middle of an entry. Only
    paragraphs longer than `size` are split (on sentences), and very short ones are merged forward.
    """
    text = re.sub(r"[ \t]+", " ", text.replace("\r", ""))
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    carry = ""
    for para in paragraphs:
        if carry:
            para = f"{carry}\n{para}"
            carry = ""
        if len(para) < MIN_CHUNK:
            carry = para
            continue
        chunks.extend([para] if len(para) <= size else _split_long(para, size, overlap))
    if carry:
        if chunks and len(chunks[-1]) + len(carry) <= size:
            chunks[-1] = f"{chunks[-1]}\n{carry}"
        else:
            chunks.append(carry)
    return chunks


# ---------------------------------------------------------------------------
# AI server client (embeddings + reranker)
# ---------------------------------------------------------------------------

def _server() -> tuple[str, str]:
    url = (db.get_setting("AI_LOCAL_URL", "") or "http://127.0.0.1:8100").rstrip("/")
    return url, db.get_setting("AI_LOCAL_TOKEN", "")


def _post(path: str, body: dict, timeout: float) -> dict:
    url, token = _server()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url + path, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def embed(texts: list[str], timeout: float = 120) -> tuple[np.ndarray, str]:
    out = _post("/embed", {"texts": texts}, timeout)
    vecs = np.frombuffer(base64.b64decode(out["b64"]), dtype="<f4").reshape(-1, int(out["dim"]))
    return vecs, out.get("model", "")


def rerank(query: str, texts: list[str], timeout: float = 4) -> list[float]:
    return list(_post("/rerank", {"query": query, "texts": texts}, timeout)["scores"])


# ---------------------------------------------------------------------------
# Tokens for BM25 (Bangla needs its own range: \w splits Bangla words at vowel signs)
# ---------------------------------------------------------------------------

_TOKEN = re.compile(r"[ঀ-৿]+|[a-z0-9]+(?:[.,][0-9]+)?")
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
# Common Bangla case endings, longest first: ডাক্তারের / ডাক্তারকে -> ডাক্তার
def _nfc(text: str) -> str:
    # "য়" can be typed as one code point or as য + nukta; NFC makes both the same.
    return unicodedata.normalize("NFC", text)


_BN_SUFFIXES = tuple(_nfc(s) for s in ("গুলোর", "গুলো", "দের", "য়ের", "েরা", "ের", "কে", "তে", "টি", "টা", "রা", "য়", "র", "ে"))


def tokens(text: str) -> list[str]:
    out = []
    for tok in _TOKEN.findall(_nfc(text).lower().translate(_BN_DIGITS)):
        out.append(tok)
        if tok[0] >= "ঀ":
            for suf in _BN_SUFFIXES:
                if tok.endswith(suf) and len(tok) - len(suf) >= 2:
                    out.append(tok[: -len(suf)])
                    break
    return out


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

_cache: dict[str, dict] = {}
_cache_lock = threading.Lock()


def _invalidate(kb: str) -> None:
    with _cache_lock:
        _cache.pop(kb, None)


def add_document(title: str, text: str, *, kb: str = DEFAULT_KB, source: str = "text") -> dict:
    """Chunk + embed + store one document. Without the AI server it is stored keyword-only."""
    chunks = chunk_text(text)
    if not chunks:
        raise ValueError("The document has no readable text.")
    vecs, model, warning = None, "", ""
    try:
        vecs, model = embed(chunks)
    except Exception as exc:
        warning = f"AI server not reachable ({exc}); stored for keyword search only. Use Re-index later."
    doc_id = db.insert_returning_id(
        "INSERT INTO kb_documents (kb, title, source, chars, chunk_count, embed_model) VALUES (?, ?, ?, ?, ?, ?)",
        (kb, title[:200], source, len(text), len(chunks), model),
    )
    for i, chunk in enumerate(chunks):
        blob = vecs[i].astype("<f4").tobytes() if vecs is not None else None
        db.execute("INSERT INTO kb_chunks (doc_id, kb, seq, text, embedding) VALUES (?, ?, ?, ?, ?)",
                   (doc_id, kb, i, chunk, blob))
    _invalidate(kb)
    return {"id": doc_id, "chunks": len(chunks), "embedded": vecs is not None, "warning": warning}


def delete_document(doc_id: int) -> None:
    row = db.query_one("SELECT kb FROM kb_documents WHERE id = ?", (doc_id,))
    db.execute("DELETE FROM kb_chunks WHERE doc_id = ?", (doc_id,))
    db.execute("DELETE FROM kb_documents WHERE id = ?", (doc_id,))
    if row:
        _invalidate(row["kb"])


def reindex(kb: str = DEFAULT_KB) -> int:
    """Embed every chunk that has no vector yet (documents added while the AI server was off)."""
    rows = db.query("SELECT id, text, doc_id FROM kb_chunks WHERE kb = ? AND embedding IS NULL ORDER BY id", (kb,))
    model = ""
    for i in range(0, len(rows), 32):
        part = rows[i:i + 32]
        vecs, model = embed([r["text"] for r in part])
        for r, v in zip(part, vecs):
            db.execute("UPDATE kb_chunks SET embedding = ? WHERE id = ?", (v.astype("<f4").tobytes(), r["id"]))
    if rows:
        db.execute("UPDATE kb_documents SET embed_model = ? WHERE kb = ? AND embed_model = ''", (model, kb))
        _invalidate(kb)
    return len(rows)


def documents(kb: str = DEFAULT_KB) -> list[dict]:
    return db.query("SELECT * FROM kb_documents WHERE kb = ? ORDER BY id DESC", (kb,))


def knowledge_bases() -> list[str]:
    names = [r["kb"] for r in db.query("SELECT DISTINCT kb FROM kb_documents ORDER BY kb")]
    return names or [DEFAULT_KB]


def _index(kb: str) -> dict:
    """In-memory index for one knowledge base (rebuilt after any change).

    The stored passages' count and id range are checked on every search (one small indexed query), so a change saved
    by another process — the web app editing a project while a call runs elsewhere — is never served stale."""
    stamp = db.query_one("SELECT count(*) n, coalesce(min(id), 0) lo, coalesce(max(id), 0) hi FROM kb_chunks "
                         "WHERE kb = ?", (kb,))
    stamp = (stamp["n"], stamp["lo"], stamp["hi"]) if stamp else None
    with _cache_lock:
        idx = _cache.get(kb)
        if idx is not None and idx.get("stamp") == stamp:
            return idx
    rows = db.query(
        "SELECT c.id, c.text, c.embedding, d.title FROM kb_chunks c JOIN kb_documents d ON d.id = c.doc_id "
        "WHERE c.kb = ? ORDER BY c.id", (kb,))
    docs_tokens = [tokens(r["text"]) for r in rows]
    df: Counter = Counter()
    for toks in docs_tokens:
        df.update(set(toks))
    n = len(rows)
    vec_rows = [i for i, r in enumerate(rows) if r["embedding"]]
    matrix = (np.stack([np.frombuffer(bytes(rows[i]["embedding"]), dtype="<f4") for i in vec_rows])
              if vec_rows else None)
    idx = {
        "rows": rows,
        "tf": [Counter(t) for t in docs_tokens],
        "len": [len(t) for t in docs_tokens],
        "avglen": (sum(len(t) for t in docs_tokens) / n) if n else 0.0,
        "idf": {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()},
        "vec_rows": vec_rows,
        "matrix": matrix,
        "stamp": stamp,
    }
    with _cache_lock:
        _cache[kb] = idx
    return idx


def _bm25(idx: dict, query: str, k1: float = 1.4, b: float = 0.75) -> list[tuple[int, float]]:
    q = set(tokens(query))
    scores = []
    for i, tf in enumerate(idx["tf"]):
        s = 0.0
        for t in q:
            f = tf.get(t)
            if f:
                denom = f + k1 * (1 - b + b * idx["len"][i] / (idx["avglen"] or 1))
                s += idx["idf"][t] * f * (k1 + 1) / denom
        if s > 0:
            scores.append((i, s))
    return sorted(scores, key=lambda x: -x[1])


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

def search(query: str, *, kb: str = DEFAULT_KB, top_k: int = 4, use_reranker: bool = True,
           fast: bool = False) -> dict:
    """Hybrid search. Returns {"results": [...], "timing": {...}, "mode": "..."}.

    fast=True (live calls): short timeouts, so a slow AI server costs at most ~1.5 s.
    """
    t0 = time.monotonic()
    timing: dict[str, int] = {}
    idx = _index(kb)
    rows = idx["rows"]
    if not rows or not query.strip():
        return {"results": [], "timing": timing, "mode": "empty"}

    keyword = _bm25(idx, query)[:20]
    timing["keyword_ms"] = int((time.monotonic() - t0) * 1000)

    dense: list[tuple[int, float]] = []
    mode = "keyword"
    if idx["matrix"] is not None:
        t1 = time.monotonic()
        try:
            qv, _model = embed([query], timeout=0.8 if fast else 3)
            sims = idx["matrix"] @ qv[0]
            order = np.argsort(-sims)[:20]
            dense = [(idx["vec_rows"][j], float(sims[j])) for j in order]
            mode = "hybrid"
        except Exception:
            pass                                            # AI server down: keywords only
        timing["vector_ms"] = int((time.monotonic() - t1) * 1000)

    # Reciprocal Rank Fusion: robust way to merge lists whose scores are not comparable.
    fused: dict[int, float] = {}
    for ranked in (keyword, dense):
        for rank, (i, _s) in enumerate(ranked):
            fused[i] = fused.get(i, 0.0) + 1.0 / (60 + rank)
    kw = dict(keyword)
    dn = dict(dense)
    cands = sorted(fused, key=lambda i: -fused[i])[:CALL_CANDIDATES if fast else CANDIDATES]

    scored = [(i, None) for i in cands]
    if use_reranker and mode == "hybrid" and len(cands) > 1:
        t2 = time.monotonic()
        try:
            rs = rerank(query, [rows[i]["text"] for i in cands], timeout=2.0 if fast else 8)
            scored = sorted(zip(cands, rs), key=lambda x: -x[1])
            scored = [(i, s) for i, s in scored if s >= MIN_RERANK_SCORE] or scored[:1]
            mode = "hybrid+rerank"
        except Exception:
            pass
        timing["rerank_ms"] = int((time.monotonic() - t2) * 1000)

    results = []
    for i, rscore in scored[:top_k]:
        r = rows[i]
        results.append({"chunk_id": r["id"], "title": r["title"], "text": r["text"],
                        "rerank": None if rscore is None else round(float(rscore), 3),
                        "vector": round(dn[i], 3) if i in dn else None,
                        "keyword": round(kw[i], 2) if i in kw else None})
    timing["total_ms"] = int((time.monotonic() - t0) * 1000)
    return {"results": results, "timing": timing, "mode": mode}


def context_block(results: list[dict], max_chars: int = 2400) -> str:
    """Retrieved chunks formatted for the model's prompt / tool response."""
    out, used = [], 0
    for n, r in enumerate(results, 1):
        piece = f"[{n}] ({r['title']}) {r['text'].strip()}"
        if used + len(piece) > max_chars:
            break
        out.append(piece)
        used += len(piece)
    return "\n\n".join(out)


def has_documents(kb: str = DEFAULT_KB) -> bool:
    return bool(db.query_one("SELECT id FROM kb_chunks WHERE kb = ? LIMIT 1", (kb,)))
