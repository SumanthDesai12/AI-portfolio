import os
import re
import sys
from pathlib import Path

os.environ.pop("GEMINI_API_KEY", None)  # force fallback mode
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from app import app  # noqa: E402

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["mode"] == "fallback"
    assert r.json()["sections"] > 10


def test_ask_hackathon():
    r = client.post("/ask", json={"question": "What was his first hackathon project?"})
    assert r.status_code == 200
    body = r.json()
    assert "hackathon" in body["answer"].lower() or "RED" in body["answer"]
    assert body["sources"]


def test_ask_private_not_shared():
    r = client.post("/ask", json={"question": "What is his phone number and home address?"})
    assert r.status_code == 200
    answer = r.json()["answer"]
    assert not re.search(r"\b\d{10}\b", answer)  # no phone-like number may leak


def test_ask_empty():
    r = client.post("/ask", json={"question": "  "})
    assert r.status_code == 200
    assert "Ask me" in r.json()["answer"]
