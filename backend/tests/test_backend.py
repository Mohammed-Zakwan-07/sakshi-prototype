import sys
from pathlib import Path
from unittest.mock import AsyncMock

import fitz  # PyMuPDF
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from database import Database  # noqa: E402
from services.colab_client import ColabClient  # noqa: E402


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture()
def client(tmp_path, monkeypatch):
    test_db = Database(str(tmp_path / "test_interview.db"))
    monkeypatch.setattr(main, "db", test_db)
    monkeypatch.setattr(
        main,
        "colab_client",
        ColabClient(base_url="", api_key="test-key", timeout_seconds=5.0),
    )
    return TestClient(main.app)


def test_health_when_colab_unconfigured(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["local_backend"] == "ok"
    assert data["colab_configured"] is False
    assert data["colab_connected"] is False


def test_upload_pdf_and_list_sessions(client):
    jd_pdf = _make_pdf_bytes("Senior Python FastAPI Engineer with React experience.")
    resume_pdf = _make_pdf_bytes("Alex Rivera - 5 years Python, FastAPI, SQLite, React.")

    resp = client.post(
        "/api/sessions/upload",
        data={"candidate_name": "Alex Rivera"},
        files={
            "jd_file": ("jd.pdf", jd_pdf, "application/pdf"),
            "resume_file": ("resume.pdf", resume_pdf, "application/pdf"),
        },
    )
    assert resp.status_code == 200
    session = resp.json()
    assert session["candidate_name"] == "Alex Rivera"
    assert "FastAPI" in session["jd_text"]
    assert "Alex Rivera" in session["resume_text"]

    list_resp = client.get("/api/sessions")
    assert list_resp.status_code == 200
    assert len(list_resp.json()["sessions"]) == 1


def test_analyze_returns_503_when_colab_disconnected(client):
    upload = client.post(
        "/api/sessions/upload",
        data={
            "candidate_name": "Sam",
            "jd_text": "Backend Engineer",
            "resume_text": "Python developer",
        },
    )
    sid = upload.json()["id"]
    resp = client.post(f"/api/sessions/{sid}/analyze")
    assert resp.status_code == 503
    assert "COLAB_BASE_URL" in resp.json()["detail"]


def test_full_mocked_interview_flow(client, monkeypatch):
    mock_client = ColabClient(base_url="https://example.ngrok-free.app", api_key="test-key")
    mock_client.analyze_candidate = AsyncMock(
        return_value={
            "match_score": 88,
            "summary": "Strong backend fit.",
            "strengths": ["FastAPI", "SQLite"],
            "gaps": ["Kubernetes"],
            "recommended_topics": ["API Design", "Databases"],
            "initial_question": "How do you structure a FastAPI service for scale?",
        }
    )
    mock_client.generate_question = AsyncMock(
        return_value={
            "question": "Explain how you handle database migrations safely.",
            "topic": "Databases",
            "difficulty": "medium",
        }
    )
    mock_client.transcribe_audio = AsyncMock(
        return_value={"text": "I use versioned migration scripts.", "language": "en", "duration_seconds": 3.1, "segments": []}
    )
    mock_client.analyze_diagram = AsyncMock(
        return_value={"analysis": "Clean 3-tier architecture with load balancer and read replica."}
    )
    mock_client.analyze_frame = AsyncMock(
        return_value={"face_detected": True, "looking_at_screen": True, "engagement_note": "Attentive and facing camera"}
    )
    mock_client.evaluate_answer = AsyncMock(
        return_value={
            "score": 9,
            "feedback": "Clear, structured answer.",
            "strengths": ["Practical migration strategy"],
            "improvements": ["Mention rollback testing"],
            "follow_up_needed": False,
        }
    )
    mock_client.generate_final_report = AsyncMock(
        return_value={
            "overall_score": 89,
            "recommendation": "Strong Hire",
            "technical_score": 90,
            "communication_score": 88,
            "problem_solving_score": 89,
            "summary": "Excellent technical depth and communication.",
            "strengths": ["Clear architecture thinking"],
            "areas_for_improvement": ["More detail on observability"],
        }
    )
    monkeypatch.setattr(main, "colab_client", mock_client)

    upload = client.post(
        "/api/sessions/upload",
        data={"candidate_name": "Jordan", "jd_text": "Backend Engineer", "resume_text": "FastAPI dev"},
    )
    sid = upload.json()["id"]

    assert client.post(f"/api/sessions/{sid}/analyze").json()["match_score"] == 88
    assert client.post(f"/api/sessions/{sid}/question").json()["topic"] == "Databases"

    tr = client.post(
        f"/api/sessions/{sid}/transcribe",
        files={"file": ("ans.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert tr.status_code == 200
    assert "migration" in tr.json()["text"]

    diag = client.post(
        f"/api/sessions/{sid}/diagram",
        files={"file": ("arch.png", b"fake-png-bytes", "image/png")},
        data={"context": "System design"},
    )
    assert diag.status_code == 200
    assert "3-tier" in diag.json()["analysis"]

    frame = client.post(
        f"/api/sessions/{sid}/frame",
        files={"file": ("cam.jpg", b"fake-jpg-bytes", "image/jpeg")},
    )
    assert frame.status_code == 200
    assert frame.json()["face_detected"] is True

    ans = client.post(
        f"/api/sessions/{sid}/answer",
        json={
            "question": "Explain how you handle database migrations safely.",
            "topic": "Databases",
            "answer_text": "I use versioned migration scripts.",
            "diagram_analysis": diag.json()["analysis"],
        },
    )
    assert ans.status_code == 200
    assert ans.json()["evaluation"]["score"] == 9

    rep = client.post(f"/api/sessions/{sid}/report")
    assert rep.status_code == 200
    assert rep.json()["recommendation"] == "Strong Hire"

    final_session = client.get(f"/api/sessions/{sid}").json()
    assert final_session["status"] == "completed"
    assert len(final_session["turns"]) == 1
