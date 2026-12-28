"""Ask Atlas RAG pipeline (LangChain + embeddings + FAISS).

HOW RAG WORKS HERE (read this to learn the implementation):
1. CHUNKING   knowledge/sumanth.md is split into overlapping chunks with
              LangChain's RecursiveCharacterTextSplitter. Small chunks =
              precise retrieval; overlap keeps context across boundaries.
2. EMBEDDINGS Each chunk is turned into a vector (list of numbers) by
              Google's embedding model via langchain-google-genai.
              Similar meaning -> vectors close together.
3. VECTOR STORE Vectors are stored in FAISS (local, in-memory index).
              No external database needed for a portfolio-sized corpus.
4. RETRIEVAL  The question is embedded the same way, FAISS returns the
              top-k chunks whose vectors are closest (semantic search,
              not keyword matching - "social impact project" finds RED
              even if those exact words differ).
5. PROMPT     Retrieved chunks are stuffed into a ChatPromptTemplate
              with rules: answer ONLY from context, never invent.
6. GENERATION Gemini (ChatGoogleGenerativeAI) writes the final answer.
              LangChain chains steps 4-6 with LCEL: retriever | prompt | llm

FALLBACK: if GEMINI_API_KEY is missing or LangChain deps are not installed,
build_rag_chain() returns None and app.py uses local keyword retrieval.
That keeps tests and free local runs working with no key.
"""
import os
from pathlib import Path

SYSTEM_PROMPT = """You are "Ask Atlas", the AI assistant on Sumanth Desai's
portfolio website. Answer ONLY using the context below.
Rules:
- If the context does not contain the answer, say that detail is not shared
  publicly and suggest a related public topic. Never invent facts.
- Never reveal or speculate about private details: family, finances, debts,
  health, exact address, phone number, passwords.
- Keep answers short (2-5 sentences), friendly, factual. Third person.
Include any URLs from the context verbatim when asked for links/certificates.

Context:
{context}

Question: {question}
Answer:"""


def chunk_knowledge(path: Path):
    """Step 1: load markdown and split into overlapping chunks."""
    from langchain_core.documents import Document
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    text = path.read_text(encoding="utf-8")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=800,        # characters per chunk
        chunk_overlap=120,     # overlap so ideas are not cut in half
        separators=["\n## ", "\n### ", "\n\n", "\n", " "],  # prefer headings
    )
    chunks = splitter.split_text(text)
    return [Document(page_content=c, metadata={"source": "sumanth.md"})
            for c in chunks if c.strip()]


def build_vector_store(documents, api_key: str):
    """Steps 2-3: embed chunks and index them in FAISS."""
    from langchain_community.vectorstores import FAISS
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    embeddings = GoogleGenerativeAIEmbeddings(
        model="models/text-embedding-004", google_api_key=api_key)
    return FAISS.from_documents(documents, embeddings)


def build_rag_chain(knowledge_path: Path, api_key: str | None = None):
    """Build the full LangChain retrieval chain, or None for fallback."""
    api_key = api_key or os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    try:
        from langchain_core.output_parsers import StrOutputParser
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_core.runnables import RunnablePassthrough
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError:
        return None  # deps not installed -> keyword fallback in app.py

    documents = chunk_knowledge(knowledge_path)
    vector_store = build_vector_store(documents, api_key)
    retriever = vector_store.as_retriever(search_kwargs={"k": 4})

    def format_docs(docs):
        return "\n\n".join(d.page_content for d in docs)

    prompt = ChatPromptTemplate.from_template(SYSTEM_PROMPT)
    llm = ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite"),
        google_api_key=api_key, temperature=0.3)

    # LCEL chain: question -> retrieved context + question -> prompt -> LLM
    chain = (
        {"context": retriever | format_docs, "question": RunnablePassthrough()}
        | prompt | llm | StrOutputParser()
    )
    return {"chain": chain, "retriever": retriever, "chunks": len(documents)}


def rag_answer(rag, question: str):
    """Run retrieval + generation; return (answer, source_snippets)."""
    docs = rag["retriever"].invoke(question)
    answer = rag["chain"].invoke(question)
    sources = [d.page_content.splitlines()[0][:80] for d in docs]
    return answer.strip(), sources
