"""Ask Atlas — AI portfolio backend.

FastAPI service that answers questions about Sumanth Desai from a public
knowledge file (knowledge/sumanth.md).

Modes:
  1. RAG mode (backend/rag.py) — if GEMINI_API_KEY is set: LangChain chunks
     knowledge/sumanth.md, embeds chunks (Google embeddings), stores vectors
     in FAISS, retrieves top-k semantically, Gemini answers from context.
  2. Fallback mode — no key/deps: local keyword retrieval returns sections.

Privacy: answers are grounded ONLY in the public knowledge file. The system
prompt forbids inventing facts or revealing private details.
"""
import os
import re
import math
from collections import Counter
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE = Path(__file__).resolve().parent.parent
KNOWLEDGE_PATH = Path(os.getenv("KNOWLEDGE_PATH", BASE / "knowledge" / "sumanth.md"))
FRONTEND_DIR = BASE / "frontend"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")

app = FastAPI(title="Ask Atlas — AI Portfolio", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------- knowledge
STOPWORDS = set(
    "the a an and or of to in is are was were what who whom whose when where "
    "why how do does did can could should would i you he she it we they me him "
    "her us them my your his its our their this that these those am be been "
    "being have has had will shall may might must about for with on at by from "
    "as into than then so such no not only own same too very just tell give "
    "show know please sumanth sumanth's desai".split()
)


def load_sections(path: Path):
    """Split markdown into sections by ## / ### headings."""
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"\n(?=#{2,3} )", text)
    sections = []
    for part in parts:
        part = part.strip()
        if not part or part.startswith("# Sumanth"):
            continue
        title_match = re.match(r"#{2,3}\s+(.*)", part)
        title = title_match.group(1).strip() if title_match else "Profile"
        body = re.sub(r"^#{2,3}\s+.*\n?", "", part).strip()
        if body:
            sections.append({"title": title, "body": body})
    return sections


def tokenize(text: str):
    return [t for t in re.findall(r"[a-z0-9+#.]+", text.lower())
            if t not in STOPWORDS and len(t) > 1]


SECTIONS = load_sections(KNOWLEDGE_PATH)

# Build LangChain RAG chain once at startup (None -> keyword fallback).
try:
    from rag import build_rag_chain, rag_answer
    RAG = build_rag_chain(KNOWLEDGE_PATH, GEMINI_API_KEY)
except Exception:
    RAG = None
DOC_FREQ = Counter()
for s in SECTIONS:
    for tok in set(tokenize(s["title"] + " " + s["body"])):
        DOC_FREQ[tok] += 1
N_DOCS = max(len(SECTIONS), 1)


def retrieve(question: str, top_k: int = 3):
    """Keyword retrieval with IDF weighting; title hits count double."""
    q_tokens = tokenize(question)
    if not q_tokens:
        return []
    scored = []
    for s in SECTIONS:
        title_tokens = Counter(tokenize(s["title"]))
        body_tokens = Counter(tokenize(s["body"]))
        score = 0.0
        for tok in q_tokens:
            idf = math.log(1 + N_DOCS / (1 + DOC_FREQ.get(tok, 0)))
            score += idf * (2.0 * title_tokens.get(tok, 0) + body_tokens.get(tok, 0))
        if score > 0:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:top_k]]


SYSTEM_PROMPT = """You are "Ask Atlas", the AI assistant on Sumanth Desai's
portfolio website. Answer ONLY using the knowledge excerpts provided.
Rules:
- If the excerpts do not contain the answer, say that detail is not shared
  publicly and suggest a related public topic. Never invent facts.
- Never reveal or speculate about private details: family, finances, debts,
  health, exact address, phone number, passwords.
- Do not overstate experience; learning-in-progress topics stay labelled so.
- Keep answers short (2-5 sentences), friendly, and factual.
- Refer to Sumanth in the third person."""


def gemini_answer(question: str, chunks) -> str:
    import httpx

    context = "\n\n".join(f"## {c['title']}\n{c['body']}" for c in chunks)
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent"
    )
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{
            "role": "user",
            "parts": [{"text": f"Knowledge excerpts:\n{context}\n\nQuestion: {question}"}],
        }],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 400},
    }
    resp = httpx.post(url, json=payload,
                      headers={"x-goog-api-key": GEMINI_API_KEY}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def fallback_answer(question: str, chunks) -> str:
    if not chunks:
        return ("That detail is not shared publicly. Try asking about Sumanth's "
                "experience, projects, hackathons, skills, or certificates.")
    # Link/certificate questions need the full list, not a trimmed excerpt.
    if any(w in question.lower() for w in ("link", "certificate", "certification")):
        picked = [c for c in chunks if "http" in c["body"]] or chunks[:1]
        parts = []
        for c in picked:
            lines = [ln.strip("- ").strip() for ln in c["body"].splitlines() if ln.strip()]
            parts.append(f"From his {c['title']} section: " + " ".join(lines))
        return "\n".join(parts)[:4000]
    top = chunks[0]
    lines = [ln.strip("- ").strip() for ln in top["body"].splitlines() if ln.strip()]
    text = " ".join(lines)
    if len(text) > 900:
        text = text[:900].rsplit(" ", 1)[0] + "…"
    return f"From his {top['title']} section: {text}"



PRIVATE_TERMS = ("phone", "home address", "exact address", "salary",
                 "debt", "loan", "password", "girlfriend", "family health")

# ------------------------------------------------------------------- routes
class AskRequest(BaseModel):
    question: str


@app.get("/health")
def health():
    return {
        "status": "ok",
        "mode": "rag-gemini" if RAG else "fallback",
        "sections": len(SECTIONS),
        "rag_chunks": RAG["chunks"] if RAG else 0,
    }


@app.post("/ask")
def ask(req: AskRequest):
    question = req.question.strip()
    if not question:
        return {"answer": "Ask me something about Sumanth — his projects, "
                          "hackathons, skills, certificates, or experience.",
                "sources": [], "mode": "fallback"}
    if any(term in question.lower() for term in PRIVATE_TERMS):
        return {"answer": "That detail is not shared publicly. Try asking "
                          "about Sumanth's experience, projects, hackathons, "
                          "skills, or certificates.",
                "sources": [], "mode": "fallback"}
    if RAG:
        try:
            answer, sources = rag_answer(RAG, question)
            return {"answer": answer, "sources": sources, "mode": "rag-gemini"}
        except Exception:
            pass  # degrade gracefully to local fallback
    chunks = retrieve(question, top_k=3)
    sources = [c["title"] for c in chunks]
    return {"answer": fallback_answer(question, chunks),
            "sources": sources, "mode": "fallback"}


@app.get("/")
def index():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
