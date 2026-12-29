"""Local multilingual RAG over data/faq.md using FAISS + sentence-transformers."""

import os
from pathlib import Path

import faiss
import numpy as np
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from sentence_transformers import SentenceTransformer

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

FAQ_PATH = ROOT_DIR / "data" / "faq.md"
INDEX_DIR = ROOT_DIR / "data" / "faiss_index"
INDEX_FILE = INDEX_DIR / "faq.index"
CHUNKS_FILE = INDEX_DIR / "chunks.txt"
EMBED_MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MIN_SCORE = 0.35

_embed_model = None
_faiss_index = None
_chunks: list[str] = []

UNKNOWN_ANSWER = (
    "I do not have that information in our FAQ, so I will not guess. "
    "I am passing your question to a human agent."
)

RAG_SYSTEM_PROMPT = (
    "You answer customer questions for a home appliance repair service using ONLY the FAQ context below. "
    "If the exact answer is not stated in the context (especially total repair cost or specific repair prices), "
    "reply with exactly NOT_FOUND. Never guess, estimate, or invent any price or policy. "
    "Keep answers short (1-2 sentences)."
)


def _load_faq_chunks() -> list[str]:
    """Split data/faq.md into one chunk per ## heading."""
    raw = FAQ_PATH.read_text(encoding="utf-8")
    parts = raw.split("\n## ")
    chunks = []
    for part in parts[1:]:
        clean = part.strip()
        if clean:
            chunks.append(clean)
    return chunks


def _get_embed_model() -> SentenceTransformer:
    global _embed_model
    if _embed_model is None:
        _embed_model = SentenceTransformer(EMBED_MODEL_NAME)
    return _embed_model


def build_or_load_index(force_rebuild: bool = False) -> tuple[faiss.Index, list[str]]:
    """Load the saved FAISS index, or build it from data/faq.md if missing."""
    global _faiss_index, _chunks
    if not force_rebuild and _faiss_index is not None and _chunks:
        return _faiss_index, _chunks

    sep = "\n---CHUNK_SEP---\n"
    if not force_rebuild and INDEX_FILE.exists() and CHUNKS_FILE.exists():
        _faiss_index = faiss.read_index(str(INDEX_FILE))
        _chunks = CHUNKS_FILE.read_text(encoding="utf-8").split(sep)
        return _faiss_index, _chunks

    chunks = _load_faq_chunks()
    model = _get_embed_model()
    vectors = model.encode(chunks, normalize_embeddings=True)
    vectors = np.asarray(vectors, dtype="float32")

    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(INDEX_FILE))
    CHUNKS_FILE.write_text(sep.join(chunks), encoding="utf-8")

    _faiss_index = index
    _chunks = chunks
    return _faiss_index, _chunks


def retrieve_faq(query: str, k: int = 3) -> list[dict]:
    """Return top-k FAQ chunks with cosine similarity scores."""
    index, chunks = build_or_load_index()
    model = _get_embed_model()
    q_vec = model.encode([query], normalize_embeddings=True)
    q_vec = np.asarray(q_vec, dtype="float32")

    scores, ids = index.search(q_vec, min(k, len(chunks)))
    results = []
    for score, idx in zip(scores[0], ids[0]):
        if idx >= 0:
            results.append({"text": chunks[idx], "score": float(score)})
    return results


def _get_rag_llm():
    model_name = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
    return ChatGroq(model=model_name, temperature=0, max_retries=0)


def answer_question(query: str, llm=None) -> dict:
    """Answer strictly from retrieved FAQ chunks, or return found=False for human handoff."""
    hits = retrieve_faq(query, k=3)
    if not hits or hits[0]["score"] < MIN_SCORE:
        return {"found": False, "answer": UNKNOWN_ANSWER, "sources": hits}

    context = "\n\n".join(f"- {h['text']}" for h in hits)
    messages = [
        SystemMessage(content=RAG_SYSTEM_PROMPT),
        HumanMessage(content=f"FAQ Context:\n{context}\n\nCustomer question: {query}"),
    ]

    try:
        model = llm if llm is not None else _get_rag_llm()
        resp = model.invoke(messages)
        text = (resp.content if hasattr(resp, "content") else str(resp)).strip()
    except Exception:
        return {"found": False, "answer": UNKNOWN_ANSWER, "sources": hits}

    if not text or "NOT_FOUND" in text.upper():
        return {"found": False, "answer": UNKNOWN_ANSWER, "sources": hits}

    return {"found": True, "answer": text, "sources": hits}


if __name__ == "__main__":
    build_or_load_index(force_rebuild=True)
    print(f"Built FAISS index with {len(_chunks)} FAQ entries.")
    for q in ["What is the visit fee?", "How much will the repair cost?", "विजिट फीस कितनी है?"]:
        print(f"\nQ: {q}")
        for h in retrieve_faq(q, k=2):
            title = h["text"].splitlines()[0]
            print(f"  [{h['score']:.3f}] {title}")

