import json
import logging
import sqlite3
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
from schemas.interview import AssessmentQuestion, CodeExecutionResult, CodingTestCase  # noqa: E402
from services.colab_client import ColabClient, ColabConnectionError  # noqa: E402
from services.evaluators import evaluate_coding  # noqa: E402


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
    monkeypatch.setattr(main.settings, "internal_api_key", "test-internal-key")
    monkeypatch.setattr(
        main,
        "colab_client",
        ColabClient(base_url="", api_key="test-key", timeout_seconds=5.0),
    )
    return TestClient(main.app, headers={"X-Internal-Key": "test-internal-key"})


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


def test_structured_plan_rejects_invalid_model_json_without_fallback(client, monkeypatch):
    mock_client = ColabClient(base_url="https://example.ngrok-free.app", api_key="test-key")
    # Invalid question (missing required 'question' field)
    mock_client.generate_assessment_question = AsyncMock(return_value={"topic": "Broken"})
    monkeypatch.setattr(main, "colab_client", mock_client)

    upload = client.post(
        "/api/sessions/upload",
        data={"candidate_name": "Dana", "jd_text": "Backend Engineer", "resume_text": "Python dev"},
    )
    sid = upload.json()["id"]

    plan_resp = client.post(f"/api/sessions/{sid}/plan")
    assert plan_resp.status_code == 502
    assert "No fallback question was fabricated" in plan_resp.json()["detail"]


def test_full_structured_multimodal_workflow(client, monkeypatch):
    mock_client = ColabClient(base_url="https://example.ngrok-free.app", api_key="test-key")
    mock_client.analyze_candidate = AsyncMock(
        return_value={
            "match_score": 85,
            "summary": "Good match.",
            "strengths": ["Python", "Compilers"],
            "gaps": ["Go"],
            "recommended_topics": ["Algorithms", "Compiler Architecture"],
            "initial_question": "",
        }
    )

    async def fake_generate_q(jd_text, resume_text, skills, assessment_type, difficulty, existing_questions):
        if assessment_type == "coding":
            return {
                "question": "Implement binary search in Python.",
                "topic": "Algorithms",
                "difficulty": "medium",
                "time_limit_seconds": 900,
                "function_name": "binary_search",
                "starter_code": "def binary_search(nums, target):\n    pass\n",
                "test_cases": [
                    {"input": "[[1,2,3,4], 3]", "expected_output": "2", "description": "Found", "is_hidden": False},
                    {"input": "[[1,2,3], 9]", "expected_output": "-1", "description": "Missing", "is_hidden": True},
                ],
                "rubric": [],
            }
        if assessment_type == "hr_behavioral":
            return {
                "question": "Describe a difficult engineering disagreement you resolved.",
                "topic": "Teamwork",
                "difficulty": "medium",
                "time_limit_seconds": 300,
                "rubric": [],
            }
        if assessment_type == "architecture":
            return {
                "question": "Draw the architecture of a compiler.",
                "topic": "Compiler Architecture",
                "difficulty": "medium",
                "time_limit_seconds": 600,
                "expected_components": ["Lexer", "Parser", "Semantic Analyzer", "IR Generator", "Optimizer", "Code Generator"],
                "expected_relationships": ["Lexer -> Parser", "Parser -> Semantic Analyzer"],
                "rubric": [],
            }
        return {
            "question": "Explain how HTTPS works to a nontechnical manager.",
            "topic": "Technical Communication",
            "difficulty": "medium",
            "time_limit_seconds": 600,
            "writing_subtype": "technical_explanation",
            "word_limit": {"min_words": 20, "max_words": 300},
            "rubric": [],
        }

    mock_client.generate_assessment_question = AsyncMock(side_effect=fake_generate_q)
    mock_client.evaluate_coding_solution = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Algorithmic Efficiency", "score": 90, "evidence": "O(log n) binary search", "notes": ""},
                {"criterion": "Edge-Case Handling", "score": 80, "evidence": "Handles empty array", "notes": ""},
                {"criterion": "Code Readability", "score": 85, "evidence": "Clear variable names", "notes": ""},
            ],
            "feedback": "Clean binary search implementation.",
            "strengths": ["Optimal time complexity"],
            "improvements": ["Add type hints"],
        }
    )
    mock_client.transcribe_audio = AsyncMock(
        return_value={
            "text": "When our team disagreed on caching, I ran a benchmark and shared objective latency numbers.",
            "language": "en",
            "duration_seconds": 8.0,
            "segments": [
                {"start": 0.0, "end": 3.5, "text": "When our team disagreed on caching,", "avg_logprob": -0.22},
                {"start": 4.3, "end": 7.8, "text": "I ran a benchmark and shared objective latency numbers.", "avg_logprob": -0.25},
            ],
        }
    )
    mock_client.evaluate_hr_response = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Relevance to Question", "score": 90, "evidence": "Directly addresses disagreement", "notes": ""},
                {"criterion": "Clarity & Structure", "score": 85, "evidence": "Clear action and outcome", "notes": ""},
                {"criterion": "Completeness", "score": 80, "evidence": "Covers resolution", "notes": ""},
                {"criterion": "Use of Examples", "score": 88, "evidence": "Caching benchmark example", "notes": ""},
                {"criterion": "Communication Effectiveness", "score": 84, "evidence": "Concise delivery", "notes": ""},
            ],
            "feedback": "Strong example using objective data.",
            "strengths": ["Data-driven resolution"],
            "improvements": ["Elaborate on stakeholder buy-in"],
        }
    )
    mock_client.interpret_diagram = AsyncMock(
        return_value={
            "components_detected": ["Lexer", "Parser", "Semantic Analyzer", "IR Generator", "Code Generator"],
            "relationships_detected": ["Lexer -> Parser", "Parser -> Semantic Analyzer"],
            "data_flow_direction": "left-to-right",
            "confidence": "high",
            "uncertainty_reason": None,
            "interpretation_summary": "Compiler pipeline from lexical analysis to code generation.",
        }
    )
    mock_client.evaluate_architecture_diagram = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Required Components", "score": 82, "evidence": "5 of 6 stages present", "notes": ""},
                {"criterion": "Component Naming Accuracy", "score": 90, "evidence": "Accurate stage names", "notes": ""},
                {"criterion": "Component Relationships", "score": 85, "evidence": "Sequential stages", "notes": ""},
                {"criterion": "Data Flow Direction", "score": 88, "evidence": "Left-to-right pipeline", "notes": ""},
                {"criterion": "Architectural Correctness", "score": 85, "evidence": "Valid compiler flow", "notes": ""},
            ],
            "feedback": "Solid compiler pipeline; optimizer stage can be made explicit.",
            "strengths": ["Clear frontend and backend separation"],
            "improvements": ["Include explicit optimization pass"],
        }
    )
    mock_client.evaluate_written_response = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Technical Accuracy", "score": 88, "evidence": "Accurate TLS summary", "notes": ""},
                {"criterion": "Audience Accessibility", "score": 92, "evidence": "Clear envelope analogy", "notes": ""},
                {"criterion": "Structure & Clarity", "score": 86, "evidence": "Well organized", "notes": ""},
                {"criterion": "Grammar & Conciseness", "score": 90, "evidence": "Clean prose", "notes": ""},
            ],
            "feedback": "Very accessible explanation for nontechnical readers.",
            "strengths": ["Effective analogy"],
            "improvements": ["Mention certificate verification briefly"],
        }
    )
    mock_client.synthesize_structured_report = AsyncMock(
        return_value={
            "summary": "Strong across engineering, behavioral, architecture, and written communication.",
            "technical_feedback": "Solid algorithmic and compiler architecture knowledge.",
            "communication_feedback": "Clear spoken and written explanations.",
            "missing_skills": ["Go"],
            "strengths": ["Binary search", "Clear diagrams"],
            "areas_for_improvement": ["Include optimizer stage"],
        }
    )
    monkeypatch.setattr(main, "colab_client", mock_client)

    upload = client.post(
        "/api/sessions/upload",
        data={"candidate_name": "Priya", "jd_text": "Systems Engineer", "resume_text": "Python & Compilers"},
    )
    sid = upload.json()["id"]
    assert client.post(f"/api/sessions/{sid}/analyze").status_code == 200

    plan_resp = client.post(f"/api/sessions/{sid}/plan")
    assert plan_resp.status_code == 200
    questions = plan_resp.json()["questions"]
    assert [q["assessment_type"] for q in questions] == [
        "coding",
        "hr_behavioral",
        "architecture",
        "written_expression",
    ]

    # 1. Coding assessment
    curr = client.get(f"/api/sessions/{sid}/current-question").json()
    q1 = curr["current_question"]
    assert q1["assessment_type"] == "coding"
    assert q1["required_input_type"] == "code"

    # Mismatched input format must be rejected
    bad_submit = client.post(
        f"/api/sessions/{sid}/questions/{q1['question_id']}/submit",
        json={
            "question_id": q1["question_id"],
            "assessment_type": "coding",
            "input_type": "text",
            "written_text": "Not allowed",
        },
    )
    assert bad_submit.status_code == 400

    # Code execution disabled safely when CODE_SANDBOX_MODE=disabled
    monkeypatch.setattr(main.code_sandbox, "mode", "disabled")
    run_res = client.post(
        f"/api/sessions/{sid}/code/run",
        json={"question_id": q1["question_id"], "code": "def binary_search(nums, target):\n    return 0\n"},
    )
    assert run_res.status_code == 200
    assert run_res.json()["execution_enabled"] is False
    assert run_res.json()["execution_status"] == "sandbox_unavailable"

    sub1 = client.post(
        f"/api/sessions/{sid}/questions/{q1['question_id']}/submit",
        json={
            "question_id": q1["question_id"],
            "assessment_type": "coding",
            "input_type": "code",
            "code": "def binary_search(nums, target):\n    return 0\n",
        },
    )
    assert sub1.status_code == 200
    assert sub1.json()["evaluation"]["evaluation_status"] == "partial_static_review"
    assert sub1.json()["evaluation"]["total_score"] is None

    # 2. HR & Behavioral + Webcam observation privacy check
    curr = client.get(f"/api/sessions/{sid}/current-question").json()
    q2 = curr["current_question"]
    assert q2["assessment_type"] == "hr_behavioral"

    # Upload audio on wrong question fails
    assert (
        client.post(
            f"/api/sessions/{sid}/questions/{q1['question_id']}/audio",
            files={"file": ("a.webm", b"audio", "audio/webm")},
        ).status_code
        == 400
    )

    tr = client.post(
        f"/api/sessions/{sid}/questions/{q2['question_id']}/audio",
        files={"file": ("hr.webm", b"audio-bytes", "audio/webm")},
    )
    assert tr.status_code == 200
    metrics = tr.json()["speech_metrics"]
    assert metrics["pronunciation_status"] == "unavailable"
    assert metrics["pause_count"] == 1
    assert metrics["speaking_rate_wpm"] > 0

    # Webcam consent & neutral observations
    assert (
        client.post(f"/api/sessions/{sid}/webcam-consent", json={"consent_given": True}).status_code
        == 200
    )
    obs = client.post(
        f"/api/sessions/{sid}/observations",
        json={
            "question_id": q2["question_id"],
            "events": [
                {"timestamp_iso": "2026-12-13T10:00:00Z", "face_detected": True, "head_orientation": "center", "gaze_category": "center"},
                {"timestamp_iso": "2026-12-13T10:00:02Z", "face_detected": True, "head_orientation": "left", "gaze_category": "left"},
            ],
        },
    )
    assert obs.status_code == 200
    assert obs.json()["total_samples"] == 2
    assert "Face detected during 100%" in obs.json()["neutral_observations"][0]

    sub2 = client.post(
        f"/api/sessions/{sid}/questions/{q2['question_id']}/submit",
        json={
            "question_id": q2["question_id"],
            "assessment_type": "hr_behavioral",
            "input_type": "voice",
            "transcript": tr.json()["text"],
            "speech_metrics": metrics,
        },
    )
    assert sub2.status_code == 200
    assert sub2.json()["evaluation"]["total_score"] == 86

    # 3. Architecture assessment (first test uncertain diagram, then confident)
    curr = client.get(f"/api/sessions/{sid}/current-question").json()
    q3 = curr["current_question"]
    assert q3["assessment_type"] == "architecture"

    uncertain_sub = client.post(
        f"/api/sessions/{sid}/questions/{q3['question_id']}/submit",
        json={
            "question_id": q3["question_id"],
            "assessment_type": "architecture",
            "input_type": "diagram",
            "diagram_interpretation": {
                "components_detected": [],
                "relationships_detected": [],
                "data_flow_direction": "",
                "confidence": "uncertain",
                "uncertainty_reason": "Blank or illegible drawing",
                "interpretation_summary": "",
            },
            "diagram_submitted": True,
        },
    )
    assert uncertain_sub.status_code == 200
    assert uncertain_sub.json()["evaluation"]["evaluation_status"] == "uncertain"
    assert uncertain_sub.json()["evaluation"]["total_score"] is None

    diag = client.post(
        f"/api/sessions/{sid}/questions/{q3['question_id']}/diagram",
        files={"file": ("arch.png", b"png-bytes", "image/png")},
    )
    assert diag.status_code == 200
    sub3 = client.post(
        f"/api/sessions/{sid}/questions/{q3['question_id']}/submit",
        json={
            "question_id": q3["question_id"],
            "assessment_type": "architecture",
            "input_type": "diagram",
            "diagram_interpretation": diag.json(),
            "diagram_submitted": True,
        },
    )
    assert sub3.status_code == 200
    assert sub3.json()["evaluation"]["total_score"] == 86

    # 4. Written expression
    curr = client.get(f"/api/sessions/{sid}/current-question").json()
    q4 = curr["current_question"]
    assert q4["assessment_type"] == "written_expression"
    sub4 = client.post(
        f"/api/sessions/{sid}/questions/{q4['question_id']}/submit",
        json={
            "question_id": q4["question_id"],
            "assessment_type": "written_expression",
            "input_type": "text",
            "written_text": "HTTPS is like sending a locked envelope with a verified seal so nobody in transit can read or alter your message.",
        },
    )
    assert sub4.status_code == 200
    assert sub4.json()["evaluation"]["total_score"] == 89

    done = client.get(f"/api/sessions/{sid}/current-question").json()
    assert done["is_interview_complete"] is True

    # Final structured report (overall_score withheld because coding was static-only without sandbox!)
    rep = client.post(f"/api/sessions/{sid}/structured-report")
    assert rep.status_code == 200
    rep_data = rep.json()
    assert rep_data["webcam_observations_excluded_from_scoring"] is True
    assert rep_data["is_complete"] is False
    assert rep_data["overall_score"] is None
    assert len(rep_data["categories"]) == 4

    # Delete observations works
    del_obs = client.delete(f"/api/sessions/{sid}/observations")
    assert del_obs.status_code == 200
    assert client.get(f"/api/sessions/{sid}").json()["observations"] is None


@pytest.mark.anyio
async def test_evaluate_coding_with_deterministic_sandbox_tests():
    q = AssessmentQuestion(
        question_id="q_001",
        assessment_type="coding",
        required_input_type="code",
        question="Add two numbers.",
        test_cases=[
            CodingTestCase(input="[1, 2]", expected_output="3"),
            CodingTestCase(input="[5, 5]", expected_output="10"),
        ],
    )
    exec_res = CodeExecutionResult(
        execution_enabled=True,
        execution_status="failed",
        sandbox_mode="docker",
        passed_count=1,
        total_count=2,
    )
    mock_client = ColabClient(base_url="https://example.ngrok-free.app", api_key="k")
    mock_client.evaluate_coding_solution = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Algorithmic Efficiency", "score": 80, "evidence": "O(1)", "notes": ""},
                {"criterion": "Edge-Case Handling", "score": 60, "evidence": "Missed one case", "notes": ""},
                {"criterion": "Code Readability", "score": 100, "evidence": "Clean", "notes": ""},
            ],
            "feedback": "1 of 2 tests passed.",
            "strengths": ["Readable"],
            "improvements": ["Fix second test case"],
        }
    )
    ev = await evaluate_coding(q, "def add(a, b): return a + b", exec_res, "Backend", mock_client)
    # 0.50*50 + 0.20*80 + 0.15*60 + 0.15*100 = 25 + 16 + 9 + 15 = 65
    assert ev.total_score == 65
    assert ev.evaluation_status == "completed"


def test_database_non_destructive_migration(tmp_path):
    db_file = str(tmp_path / "legacy.db")
    with sqlite3.connect(db_file) as conn:
        conn.executescript(
            """
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                candidate_name TEXT NOT NULL,
                jd_text TEXT NOT NULL,
                resume_text TEXT NOT NULL,
                analysis_json TEXT,
                report_json TEXT,
                frame_notes_json TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'uploaded',
                created_at TEXT NOT NULL
            );
            CREATE TABLE turns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                question TEXT NOT NULL,
                topic TEXT,
                answer TEXT NOT NULL,
                diagram_analysis TEXT,
                evaluation_json TEXT,
                created_at TEXT NOT NULL
            );
            INSERT INTO sessions (id, candidate_name, jd_text, resume_text, status, created_at)
            VALUES ('old123', 'Legacy User', 'JD', 'Resume', 'completed', '2026-01-01T00:00:00Z');
            INSERT INTO turns (session_id, question, topic, answer, evaluation_json, created_at)
            VALUES ('old123', 'Old Q', 'General', 'Old A', '{"score": 8}', '2026-01-01T00:01:00Z');
            """
        )

    migrated = Database(db_file)
    sess = migrated.get_session("old123")
    assert sess is not None
    assert sess["candidate_name"] == "Legacy User"
    assert len(sess["turns"]) == 1
    assert sess["turns"][0]["answer"] == "Old A"


def test_plan_generation_retries_on_422_and_succeeds_with_realistic_resume_jd(client, monkeypatch, caplog):
    """Verify up to 2 retries with validation_feedback when Colab returns HTTP 422, and no PII in logs."""
    caplog.set_level(logging.WARNING, logger="sakshi.backend")
    mock_client = ColabClient(base_url="https://example.ngrok-free.app", api_key="test-key")
    mock_client.analyze_candidate = AsyncMock(
        return_value={
            "match_score": 87,
            "summary": "Strong Python/FastAPI and distributed systems background.",
            "strengths": ["Python", "FastAPI", "PostgreSQL", "System Design"],
            "gaps": ["Compiler optimization"],
            "recommended_topics": ["Algorithms", "Backend Architecture", "Technical Writing"],
            "initial_question": "",
        }
    )

    coding_attempts = {"count": 0}

    async def realistic_generate(
        jd_text,
        resume_text,
        skills,
        assessment_type,
        difficulty,
        existing_questions,
        validation_feedback=None,
    ):
        if assessment_type == "coding":
            coding_attempts["count"] += 1
            if coding_attempts["count"] == 1:
                raise ColabConnectionError(
                    "Colab validation error (HTTP 422): Model returned invalid JSON (Expecting ',' delimiter: line 7 column 23)",
                    status_code=422,
                    upstream_status_code=422,
                )
            assert validation_feedback is not None
            assert "422" in validation_feedback
            return {
                "question": "Given a list of request timestamps, implement a sliding-window rate limiter in Python.",
                "topic": "Algorithms & Rate Limiting",
                "difficulty": "medium",
                "time_limit_seconds": 900,
                "function_name": "is_allowed",
                "starter_code": "def is_allowed(timestamps, now, window_sec, limit):\n    pass",
                "test_cases": [
                    {"input": [[1, 2, 3], 4, 10, 3], "expected_output": False, "description": "Limit reached", "is_hidden": False},
                    {"input": [[1, 2], 15, 10, 3], "expected_output": True, "description": "Expired window", "is_hidden": True},
                ],
                "rubric": [
                    {"name": "Correctness", "description": "Window eviction accuracy", "weight": 0.5},
                    {"name": "Efficiency", "description": "O(n) or O(log n) pruning", "weight": 0.5},
                ],
            }
        if assessment_type == "hr_behavioral":
            return {
                "question": "Tell me about a production incident you helped diagnose and what changed afterward.",
                "topic": "Ownership & Incident Response",
                "difficulty": "medium",
                "time_limit_seconds": 300,
                "rubric": [
                    {"name": "Clarity", "description": "Structured STAR narrative", "weight": 0.5},
                    {"name": "Ownership", "description": "Follow-up preventive actions", "weight": 0.5},
                ],
            }
        if assessment_type == "architecture":
            return {
                "question": "Draw the architecture of an asynchronous PDF processing and API gateway pipeline.",
                "topic": "Distributed Backend Architecture",
                "difficulty": "medium",
                "time_limit_seconds": 600,
                "expected_components": ["Client", "API Gateway", "FastAPI Service", "Worker Queue", "Database"],
                "expected_relationships": ["Client -> API Gateway", "API Gateway -> FastAPI Service", "FastAPI Service -> Worker Queue"],
                "rubric": [
                    {"name": "Components", "description": "Includes queue and storage", "weight": 0.5},
                    {"name": "Data Flow", "description": "Async decoupling", "weight": 0.5},
                ],
            }
        return {
            "question": "Explain database indexing trade-offs to a nontechnical product manager.",
            "topic": "Written Technical Communication",
            "difficulty": "medium",
            "time_limit_seconds": 600,
            "writing_subtype": "technical_explanation",
            "word_limit": {"min_words": 100, "max_words": 350},
            "rubric": [
                {"name": "Accessibility", "description": "Avoids unexplained jargon", "weight": 0.5},
                {"name": "Accuracy", "description": "Covers read vs write trade-off", "weight": 0.5},
            ],
        }

    mock_client.generate_assessment_question = AsyncMock(side_effect=realistic_generate)
    monkeypatch.setattr(main, "colab_client", mock_client)

    realistic_jd = (
        "Senior Backend Engineer (Python / FastAPI): Design scalable REST APIs, optimize PostgreSQL queries, "
        "build rate limiters and async job pipelines, and mentor junior engineers."
    )
    realistic_resume = (
        "SECRET_CANDIDATE_PII_NAME_MEERA_PATEL | Phone: 555-0199 | "
        "6 years building Python FastAPI microservices, Redis rate limiters, PostgreSQL schemas, and React dashboards."
    )

    upload = client.post(
        "/api/sessions/upload",
        data={
            "candidate_name": "Meera Patel",
            "jd_text": realistic_jd,
            "resume_text": realistic_resume,
        },
    )
    assert upload.status_code == 200
    sid = upload.json()["id"]

    assert client.post(f"/api/sessions/{sid}/analyze").status_code == 200
    plan_resp = client.post(f"/api/sessions/{sid}/plan")
    assert plan_resp.status_code == 200
    plan = plan_resp.json()

    assert coding_attempts["count"] == 2
    assert len(plan["questions"]) == 4
    assert [q["assessment_type"] for q in plan["questions"]] == [
        "coding",
        "hr_behavioral",
        "architecture",
        "written_expression",
    ]
    # Verify JSON-value test_cases coerced to JSON strings cleanly
    assert plan["questions"][0]["test_cases"][0]["expected_output"] == "false"

    # Verify logs contain retry info without sensitive resume/JD/candidate PII
    log_text = "\n".join(r.message for r in caplog.records)
    assert "section=coding" in log_text
    assert "SECRET_CANDIDATE_PII_NAME_MEERA_PATEL" not in log_text
    assert "555-0199" not in log_text


def test_colab_notebook_json_extractor_and_schema_validation(monkeypatch):
    """Validate the Colab notebook's fence-stripping, balanced-brace parsing, Pydantic schemas, and retry logic."""
    import types

    # Stub Colab-only packages so Cell 5 pure-Python schema/retry helpers can be tested locally.
    for mod_name in ("numpy", "PIL", "PIL.Image", "qwen_vl_utils"):
        stub = types.ModuleType(mod_name)
        if mod_name == "qwen_vl_utils":
            stub.process_vision_info = lambda *a, **kw: (None, None)
        if mod_name == "PIL":
            stub.Image = types.ModuleType("PIL.Image")
        monkeypatch.setitem(sys.modules, mod_name, stub)

    nb_path = BACKEND_DIR.parent / "colab" / "ai_inference_server.ipynb"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    cell5_source = "".join(nb["cells"][10]["source"])

    # Load Cell 5 up through _generate_validated_json (before GPU functions run)
    helper_end = cell5_source.index("def analyze_candidate(")
    ns = {}
    exec(compile(cell5_source[:helper_end], "colab_cell5_helpers", "exec"), ns)

    fenced = 'Sure, here is the JSON:\n```json\n{\n  "question": "Implement binary search in Python.",\n  "topic": "Algorithms",\n  "difficulty": "medium",\n  "time_limit_seconds": 900,\n  "function_name": "binary_search",\n  "starter_code": "def binary_search(nums, target):\\n    pass",\n  "test_cases": [\n    {"input": "[[1,2,3], 2]", "expected_output": "1", "description": "Middle element", "is_hidden": false},\n    {"input": "[[1,2,3], 9]", "expected_output": "-1", "description": "Not found", "is_hidden": true}\n  ],\n  "rubric": [\n    {"name": "Correctness", "description": "Passes tests", "weight": 0.6},\n    {"name": "Complexity", "description": "O(log n)", "weight": 0.4}\n  ]\n}\n```\nHope this helps!'
    parsed = ns["_extract_json"](fenced)
    validated = ns["CodingQuestionSchema"].model_validate(parsed)
    assert validated.function_name == "binary_search"
    assert len(validated.test_cases) == 2

    with pytest.raises(ValueError, match="invalid JSON"):
        ns["_extract_json"]('{"question": "broken" "topic": "missing comma"}')

    # Verify _generate_validated_json retries with error feedback and succeeds on attempt 2
    calls = []

    def fake_qwen(system_prompt, user_prompt, max_new_tokens=800, deterministic=True, schema_model=None):
        calls.append({"user_prompt": user_prompt, "deterministic": deterministic, "schema_model": schema_model})
        if len(calls) == 1:
            return '{"question": "Implement LRU cache" "topic": "Data Structures"}'
        return fenced

    ns["_run_qwen_chat"] = fake_qwen
    res = ns["_generate_validated_json"](
        system_prompt="Return JSON",
        user_prompt="Generate coding question",
        schema_model=ns["CodingQuestionSchema"],
        task_label="question:coding",
    )
    assert len(calls) == 2
    assert calls[0]["deterministic"] is True
    assert calls[0]["schema_model"] is ns["CodingQuestionSchema"]
    assert "Validation Error:" in calls[1]["user_prompt"]
    assert res["function_name"] == "binary_search"
    # Unambiguous 0.6/0.4 fractional rubric is deterministically normalized to 60.0/40.0 without retry
    assert [c["weight"] for c in res["rubric"]] == [60.0, 40.0]
    assert len(ns["RECENT_RAW_MODEL_LOGS"]) == 1

    # Verify all four Colab category schemas accept 0-100 percentage weights (including weight=30)
    hr_valid = ns["HRQuestionSchema"].model_validate({
        "question": "Describe a time you resolved a production outage.",
        "topic": "Incident Response",
        "difficulty": "medium",
        "time_limit_seconds": 300,
        "rubric": [
            {"name": "Relevance", "description": "Addresses outage", "weight": 30},
            {"name": "Clarity", "description": "Clear STAR format", "weight": 25},
            {"name": "Examples", "description": "Concrete metrics", "weight": 25},
            {"name": "Communication", "description": "Concise delivery", "weight": 20},
        ],
    })
    assert sum(c.weight for c in hr_valid.rubric) == 100.0

    arch_valid = ns["ArchitectureQuestionSchema"].model_validate({
        "question": "Draw a compiler pipeline architecture.",
        "topic": "Compilers",
        "difficulty": "medium",
        "time_limit_seconds": 600,
        "expected_components": ["Lexer", "Parser", "IR", "CodeGen"],
        "expected_relationships": ["Lexer -> Parser", "Parser -> IR"],
        "rubric": [
            {"name": "Components", "description": "All stages", "weight": 40},
            {"name": "Data Flow", "description": "Correct arrows", "weight": 35},
            {"name": "Correctness", "description": "Valid passes", "weight": 25},
        ],
    })
    assert sum(c.weight for c in arch_valid.rubric) == 100.0

    written_valid = ns["WrittenQuestionSchema"].model_validate({
        "question": "Explain TLS to a product manager.",
        "topic": "Technical Writing",
        "difficulty": "medium",
        "time_limit_seconds": 600,
        "writing_subtype": "technical_explanation",
        "word_limit": {"min_words": 80, "max_words": 300},
        "rubric": [
            {"name": "Accuracy", "description": "Sound concepts", "weight": 35},
            {"name": "Accessibility", "description": "Clear analogies", "weight": 35},
            {"name": "Clarity", "description": "Well structured", "weight": 30},
        ],
    })
    assert sum(c.weight for c in written_valid.rubric) == 100.0

    # Verify ambiguous/invalid totals (e.g. sum=60) are rejected, never blindly clamped
    with pytest.raises(Exception, match="sum to 100"):
        ns["HRQuestionSchema"].model_validate({
            "question": "Describe a difficult team conflict.",
            "topic": "Teamwork",
            "difficulty": "medium",
            "time_limit_seconds": 300,
            "rubric": [
                {"name": "Relevance", "description": "On topic", "weight": 30},
                {"name": "Clarity", "description": "Structured", "weight": 30},
            ],
        })

    # Verify all retries failing raises ValueError without fabricating fallback
    ns["_run_qwen_chat"] = lambda *a, **kw: '{"broken": '
    with pytest.raises(ValueError, match="failed schema validation"):
        ns["_generate_validated_json"](
            system_prompt="Return JSON",
            user_prompt="Generate HR question",
            schema_model=ns["HRQuestionSchema"],
            task_label="question:hr_behavioral",
        )


def test_backend_rubric_weight_validation_and_normalization():
    """Verify backend AssessmentQuestion standardizes 0-100 percentages and rejects ambiguous totals."""
    q = AssessmentQuestion(
        question_id="q_hr_1",
        assessment_type="hr_behavioral",
        required_input_type="voice",
        question="Tell me about a time you mentored a teammate.",
        rubric=[
            {"name": "Relevance", "description": "Mentoring focus", "weight": 0.4},
            {"name": "Clarity", "description": "STAR structure", "weight": 0.35},
            {"name": "Impact", "description": "Measurable outcome", "weight": 0.25},
        ],
    )
    assert [c.weight for c in q.rubric] == [40.0, 35.0, 25.0]

    with pytest.raises(ValueError, match="sum to 100"):
        AssessmentQuestion(
            question_id="q_hr_bad",
            assessment_type="hr_behavioral",
            required_input_type="voice",
            question="Tell me about a time you mentored a teammate.",
            rubric=[
                {"name": "Relevance", "description": "Mentoring focus", "weight": 30},
                {"name": "Clarity", "description": "STAR structure", "weight": 30},
            ],
        )


def test_section_wise_plan_generation_and_audio_format_validation(client, monkeypatch):
    """Verify section-wise /plan/question + /plan/commit and unsupported audio rejection."""
    async def fake_gen_q(**kwargs):
        sec = kwargs["assessment_type"]
        if sec == "coding":
            return {
                "question": "Implement two_sum(nums, target).",
                "topic": "Arrays",
                "difficulty": "medium",
                "time_limit_seconds": 900,
                "function_name": "two_sum",
                "starter_code": "def two_sum(nums, target):\n    pass",
                "test_cases": [
                    {"input": "[[2,7,11], 9]", "expected_output": "[0, 1]", "description": "basic", "is_hidden": False},
                    {"input": "[[3,2,4], 6]", "expected_output": "[1, 2]", "description": "second", "is_hidden": True},
                ],
                "rubric": [
                    {"name": "Correctness", "description": "Passes tests", "weight": 60},
                    {"name": "Complexity", "description": "O(n) time", "weight": 40},
                ],
            }
        return {
            "question": "Tell me about a challenging bug you resolved.",
            "topic": "Ownership",
            "difficulty": "medium",
            "time_limit_seconds": 300,
            "rubric": [
                {"name": "Clarity", "description": "STAR structure", "weight": 50},
                {"name": "Impact", "description": "Clear outcome", "weight": 50},
            ],
        }

    monkeypatch.setattr(main.colab_client, "generate_assessment_question", fake_gen_q)

    up = client.post(
        "/api/sessions/upload",
        data={"candidate_name": "Bob", "jd_text": "Python engineer", "resume_text": "3 yrs Python"},
    )
    sid = up.json()["id"]

    q1 = client.post(
        f"/api/sessions/{sid}/plan/question",
        json={"assessment_type": "coding", "difficulty": "medium", "question_index": 1, "existing_questions": []},
    )
    assert q1.status_code == 200
    assert q1.json()["question_id"] == "q_001"

    q2 = client.post(
        f"/api/sessions/{sid}/plan/question",
        json={"assessment_type": "hr_behavioral", "difficulty": "medium", "question_index": 2, "existing_questions": [q1.json()["question"]]},
    )
    assert q2.status_code == 200
    assert q2.json()["question_id"] == "q_002"

    commit = client.post(
        f"/api/sessions/{sid}/plan/commit",
        json={
            "config": {
                "section_order": ["coding", "hr_behavioral"],
                "section_counts": {"coding": 1, "hr_behavioral": 1},
                "difficulty": "medium",
            },
            "questions": [q1.json(), q2.json()],
        },
    )
    assert commit.status_code == 200
    assert len(commit.json()["questions"]) == 2

    bad_audio = client.post(
        f"/api/sessions/{sid}/questions/q_002/audio",
        files={"file": ("notes.txt", b"not audio", "text/plain")},
    )
    assert bad_audio.status_code == 400
    assert "Unsupported audio format" in bad_audio.json()["detail"]


@pytest.mark.anyio
async def test_docker_sandbox_handles_windows_daemon_unavailable(monkeypatch):
    """Verify Docker sandbox reports sandbox_unavailable cleanly when Docker daemon is stopped."""
    import subprocess
    from config import Settings
    from services.code_sandbox import CodeSandboxService

    monkeypatch.setattr("services.code_sandbox.shutil.which", lambda _: "docker")

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=args[0],
            returncode=1,
            stdout="",
            stderr="failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine",
        )

    monkeypatch.setattr("services.code_sandbox.subprocess.run", fake_run)

    sandbox = CodeSandboxService(Settings(code_sandbox_mode="docker"))
    q = AssessmentQuestion(
        question_id="q_001",
        assessment_type="coding",
        required_input_type="code",
        question="Add two numbers.",
        starter_code="def add(a, b):\n    return a + b",
        function_name="add",
        test_cases=[{"input": "[1, 2]", "expected_output": "3", "description": "basic"}],
    )
    res = await sandbox.execute_python("def add(a, b):\n    return a + b", q)
    assert res.execution_enabled is False
    assert res.execution_status == "sandbox_unavailable"
    assert "Docker daemon is not running" in (res.error_message or "")


def test_candidate_auth_isolation_timers_monitoring_and_score_hiding(client, monkeypatch):
    """End-to-end verification of candidate login, isolation, timers, monitoring, score hiding, and final report gating."""
    mock_client = ColabClient(base_url="https://example.ngrok-free.app", api_key="test-key")
    mock_client.analyze_candidate = AsyncMock(
        return_value={
            "match_score": 91,
            "summary": "Strong match for role.",
            "strengths": ["Python", "FastAPI"],
            "gaps": ["Kafka"],
            "recommended_topics": ["APIs", "Systems"],
            "initial_question": "Describe an API you scaled.",
        }
    )

    async def fake_gen_q(**kwargs):
        sec = kwargs["assessment_type"]
        if sec == "coding":
            return {
                "question": "Implement sum_pair(nums, target).",
                "topic": "Arrays",
                "difficulty": "medium",
                "time_limit_seconds": 600,
                "function_name": "sum_pair",
                "starter_code": "def sum_pair(nums, target):\n    pass",
                "test_cases": [
                    {"input": "[[2, 7], 9]", "expected_output": "[0, 1]", "description": "visible", "is_hidden": False},
                    {"input": "[[1, 3], 4]", "expected_output": "[0, 1]", "description": "secret", "is_hidden": True},
                ],
                "rubric": [
                    {"name": "Correctness", "description": "Tests", "weight": 60},
                    {"name": "Efficiency", "description": "O(n)", "weight": 40},
                ],
            }
        if sec == "hr_behavioral":
            return {
                "question": "Tell me about handling an urgent production incident.",
                "topic": "Ownership",
                "difficulty": "medium",
                "time_limit_seconds": 300,
                "rubric": [
                    {"name": "Clarity", "description": "STAR", "weight": 50},
                    {"name": "Impact", "description": "Outcome", "weight": 50},
                ],
            }
        if sec == "architecture":
            return {
                "question": "Design a rate limiter service.",
                "topic": "System Design",
                "difficulty": "medium",
                "time_limit_seconds": 600,
                "expected_components": ["API Gateway", "Redis", "Rate Limiter"],
                "expected_relationships": ["API Gateway -> Rate Limiter"],
                "rubric": [
                    {"name": "Components", "description": "Key parts", "weight": 50},
                    {"name": "Flow", "description": "Data flow", "weight": 50},
                ],
            }
        return {
            "question": "Explain database indexing to a product manager.",
            "topic": "Technical Writing",
            "difficulty": "medium",
            "time_limit_seconds": 600,
            "writing_subtype": "technical_explanation",
            "word_limit": {"min_words": 50, "max_words": 300},
            "rubric": [
                {"name": "Clarity", "description": "Accessible", "weight": 50},
                {"name": "Accuracy", "description": "Correct", "weight": 50},
            ],
        }

    mock_client.generate_assessment_question = fake_gen_q
    mock_client.evaluate_coding_solution = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Algorithmic Efficiency", "score": 85, "evidence": "O(n)", "notes": ""},
                {"criterion": "Edge-Case Handling", "score": 80, "evidence": "Handled", "notes": ""},
                {"criterion": "Code Readability", "score": 90, "evidence": "Clean", "notes": ""},
            ],
            "feedback": "Clean solution.",
            "strengths": ["Clear logic"],
            "improvements": ["Add docstrings"],
        }
    )
    mock_client.transcribe_audio = AsyncMock(
        return_value={
            "text": "I isolated the failing database query and rolled out a hotfix.",
            "language": "en",
            "duration_seconds": 6.0,
            "segments": [{"start": 0.0, "end": 5.5, "text": "I isolated...", "avg_logprob": -0.2}],
        }
    )
    mock_client.evaluate_hr_response = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Relevance to Question", "score": 90, "evidence": "On topic", "notes": ""},
                {"criterion": "Clarity & Structure", "score": 85, "evidence": "Clear", "notes": ""},
                {"criterion": "Completeness", "score": 85, "evidence": "Complete", "notes": ""},
                {"criterion": "Use of Examples", "score": 88, "evidence": "Concrete", "notes": ""},
                {"criterion": "Communication Effectiveness", "score": 90, "evidence": "Concise", "notes": ""},
            ],
            "feedback": "Strong incident ownership.",
            "strengths": ["Clear action"],
            "improvements": ["Quantify impact"],
        }
    )
    mock_client.interpret_diagram = AsyncMock(
        return_value={
            "components_detected": ["API Gateway", "Rate Limiter", "Redis"],
            "relationships_detected": ["API Gateway -> Rate Limiter", "Rate Limiter -> Redis"],
            "data_flow_direction": "Left to right",
            "confidence": "high",
            "uncertainty_reason": None,
            "interpretation_summary": "Complete rate limiter diagram.",
        }
    )
    mock_client.evaluate_architecture_diagram = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Required Components", "score": 95, "evidence": "All present", "notes": ""},
                {"criterion": "Component Naming Accuracy", "score": 90, "evidence": "Accurate", "notes": ""},
                {"criterion": "Component Relationships", "score": 88, "evidence": "Clear", "notes": ""},
                {"criterion": "Data Flow Direction", "score": 90, "evidence": "Left to right", "notes": ""},
                {"criterion": "Architectural Correctness", "score": 92, "evidence": "Sound", "notes": ""},
            ],
            "feedback": "Solid architecture.",
            "strengths": ["Clear separation"],
            "improvements": ["Add fallback policy"],
        }
    )
    mock_client.synthesize_structured_report = AsyncMock(
        return_value={
            "summary": "Overall solid candidate performance across completed sections.",
            "technical_feedback": "Strong coding and architecture.",
            "communication_feedback": "Clear verbal communication.",
            "missing_skills": ["Kafka"],
            "strengths": ["FastAPI", "System Design"],
            "areas_for_improvement": ["Time management on final prompt"],
        }
    )
    monkeypatch.setattr(main, "colab_client", mock_client)
    monkeypatch.setattr(main.code_sandbox, "mode", "disabled")

    anon = TestClient(main.app)

    # Unauthenticated access blocked
    assert anon.get("/api/auth/me").status_code == 401
    assert anon.get("/api/sessions").status_code == 401
    assert anon.post("/api/sessions/upload", data={"candidate_name": "X", "jd_text": "Y", "resume_text": "Z"}).status_code == 401

    # Invalid login rejected
    bad_login = anon.post("/api/auth/login", json={"identifier": "alex.rivera@sakshi.example", "password": "wrong"})
    assert bad_login.status_code == 401

    # Valid login for candidate 1 & candidate 2
    login1 = anon.post("/api/auth/login", json={"identifier": "alex.rivera@sakshi.example", "password": "Candidate@123"})
    assert login1.status_code == 200
    tok1 = login1.json()["token"]
    h1 = {"Authorization": f"Bearer {tok1}"}

    login2 = anon.post("/api/auth/login", json={"identifier": "cand_002", "password": "Candidate@123"})
    assert login2.status_code == 200
    tok2 = login2.json()["token"]
    h2 = {"Authorization": f"Bearer {tok2}"}

    # Dashboard hides match_score/resume/JD
    me1 = anon.get("/api/auth/me", headers=h1)
    assert me1.status_code == 200
    me1_data = me1.json()
    assert me1_data["interview_status"] == "Not Started"
    assert me1_data["candidate"]["candidate_name"] == "Alex Rivera"
    assert "resume_text" not in me1_data
    assert "jd_text" not in me1_data
    assert "match_score" not in me1_data

    # Candidate cannot list sessions or upload resume/JD
    assert anon.get("/api/sessions", headers=h1).status_code == 403
    assert anon.post("/api/sessions/upload", headers=h1, data={"jd_text": "x", "resume_text": "y"}).status_code == 403

    # Start interview using predefined profile
    start1 = anon.post("/api/candidate/start", headers=h1)
    assert start1.status_code == 200
    sid1 = start1.json()["session_id"]
    assert "jd_text" not in start1.json()

    # Cross-candidate isolation: cand_002 cannot access cand_001's session
    assert anon.get(f"/api/sessions/{sid1}", headers=h2).status_code == 403
    assert anon.post(f"/api/sessions/{sid1}/plan", headers=h2).status_code == 403

    # Generate plan & check hidden rubrics/tests are stripped
    plan_res = anon.post(f"/api/sessions/{sid1}/plan", headers=h1)
    assert plan_res.status_code == 200
    for q in plan_res.json()["questions"]:
        assert q["rubric"] == []
        assert q["expected_components"] == []
        assert all(not tc["is_hidden"] for tc in q["test_cases"])

    # Current question starts timer & persists across refresh
    cq1 = anon.get(f"/api/sessions/{sid1}/current-question", headers=h1).json()
    assert cq1["current_question"]["question_id"] == "q_001"
    deadline_first = cq1["question_timing"]["deadline_at"]
    cq1_refresh = anon.get(f"/api/sessions/{sid1}/current-question", headers=h1).json()
    assert cq1_refresh["question_timing"]["deadline_at"] == deadline_first

    # Draft save & code run disabled cleanly for candidate submission-only coding
    assert anon.post(f"/api/sessions/{sid1}/questions/q_001/draft", headers=h1, json={"code": "def sum_pair(n,t):\n pass"}).status_code == 200
    run_res = anon.post(f"/api/sessions/{sid1}/code/run", headers=h1, json={"question_id": "q_001", "code": "def sum_pair(n,t):\n pass"}).json()
    assert run_res["execution_enabled"] is False
    assert run_res["execution_status"] == "sandbox_unavailable"
    assert run_res["test_results"] == []
    assert run_res["passed_count"] == 0

    # Submit coding: response has NO evaluation/scores
    sub1 = anon.post(
        f"/api/sessions/{sid1}/questions/q_001/submit",
        headers=h1,
        json={"question_id": "q_001", "assessment_type": "coding", "input_type": "code", "code": "def sum_pair(nums, target):\n    return [0, 1]"},
    )
    assert sub1.status_code == 200
    assert "evaluation" not in sub1.json()
    assert sub1.json()["status_message"] == "Answer submitted successfully."

    # Report blocked while interview incomplete
    assert anon.post(f"/api/sessions/{sid1}/structured-report", headers=h1).status_code == 403
    assert anon.get(f"/api/sessions/{sid1}/report", headers=h1).status_code == 403

    # HR behavioral: enforce mandatory webcam + non-silent transcript
    anon.post(f"/api/sessions/{sid1}/webcam-consent", headers=h1, json={"consent_given": True})
    anon.post(
        f"/api/sessions/{sid1}/observations",
        headers=h1,
        json={"question_id": "q_002", "events": [{"timestamp_iso": "2026-12-16T10:00:00Z", "face_detected": True, "head_orientation": "center", "gaze_category": "center"}]},
    )
    tr_res = anon.post(
        f"/api/sessions/{sid1}/questions/q_002/audio",
        headers=h1,
        files={"file": ("hr.webm", b"fake-audio", "audio/webm")},
    )
    assert tr_res.status_code == 200
    assert tr_res.json()["speech_metrics"] is None

    no_cam_hr = anon.post(
        f"/api/sessions/{sid1}/questions/q_002/submit",
        headers=h1,
        json={"question_id": "q_002", "assessment_type": "hr_behavioral", "input_type": "voice", "transcript": "I fixed it.", "webcam_active": False},
    )
    assert no_cam_hr.status_code == 400

    silent_hr = anon.post(
        f"/api/sessions/{sid1}/questions/q_002/submit",
        headers=h1,
        json={"question_id": "q_002", "assessment_type": "hr_behavioral", "input_type": "voice", "transcript": "   ", "webcam_active": True},
    )
    assert silent_hr.status_code == 400

    sub2 = anon.post(
        f"/api/sessions/{sid1}/questions/q_002/submit",
        headers=h1,
        json={"question_id": "q_002", "assessment_type": "hr_behavioral", "input_type": "voice", "transcript": tr_res.json()["text"], "webcam_active": True},
    )
    assert sub2.status_code == 200
    assert "evaluation" not in sub2.json()

    # Architecture diagram: capture hides raw VLM details, submit reads server-saved interpretation
    diag_res = anon.post(
        f"/api/sessions/{sid1}/questions/q_003/diagram",
        headers=h1,
        files={"file": ("diag.png", b"fake-png", "image/png")},
    )
    assert diag_res.status_code == 200
    assert diag_res.json()["diagram_captured"] is True
    assert "components_detected" not in diag_res.json()

    sub3 = anon.post(
        f"/api/sessions/{sid1}/questions/q_003/submit",
        headers=h1,
        json={"question_id": "q_003", "assessment_type": "architecture", "input_type": "diagram", "diagram_submitted": True},
    )
    assert sub3.status_code == 200
    assert "evaluation" not in sub3.json()

    # Tab switching monitoring events (deduplicated)
    mon = anon.post(
        f"/api/sessions/{sid1}/monitoring",
        headers=h1,
        json={
            "events": [
                {"event_id": "e1", "event_type": "tab_hidden", "timestamp_iso": "2026-12-16T10:05:00Z", "question_id": "q_004"},
                {"event_id": "e1", "event_type": "tab_hidden", "timestamp_iso": "2026-12-16T10:05:00Z", "question_id": "q_004"},
                {"event_id": "e2", "event_type": "returned", "timestamp_iso": "2026-12-16T10:05:04Z", "duration_away_seconds": 4.0, "question_id": "q_004"},
            ]
        },
    )
    assert mon.status_code == 200
    assert mon.json()["total_departures"] == 1
    assert mon.json()["total_away_seconds"] == 4.0

    # Written question times out with empty draft
    to4 = anon.post(f"/api/sessions/{sid1}/questions/q_004/timeout", headers=h1, json={})
    assert to4.status_code == 200
    assert to4.json()["timing_status"] == "timed_out"

    # Session GET still hides turn evaluations
    sess_view = anon.get(f"/api/sessions/{sid1}", headers=h1).json()
    assert all("evaluation" not in t for t in sess_view["turns"])

    # Now final report unlocks and includes timing, monitoring, and webcam sections
    rep = anon.post(f"/api/sessions/{sid1}/structured-report", headers=h1)
    assert rep.status_code == 200
    rep_data = rep.json()
    assert rep_data["candidate_name"] == "Alex Rivera"
    assert rep_data["job_title"] == "Senior Full-Stack & Python Engineer"
    assert rep_data["late_or_timed_out_count"] == 1
    assert rep_data["monitoring_summary"]["total_departures"] == 1
    assert rep_data["webcam_observations"]["total_samples"] == 1
    assert rep_data["resume_job_suitability"]["match_score"] == 91

    # Candidate 2 still blocked from Candidate 1's report
    assert anon.get(f"/api/sessions/{sid1}/report", headers=h2).status_code == 403

    # Logout invalidates token
    assert anon.post("/api/auth/logout", headers=h1).status_code == 200
    assert anon.get("/api/auth/me", headers=h1).status_code == 401


@pytest.mark.anyio
async def test_diagram_penalty_coding_static_review_and_written_validation():
    """Verify random/irrelevant diagrams are penalised, boilerplate coding scores 0, and writing metadata leakage is rejected."""
    from schemas.interview import DiagramInterpretation
    from services.evaluators import evaluate_architecture

    arch_q = AssessmentQuestion(
        question_id="q_arch",
        assessment_type="architecture",
        required_input_type="diagram",
        question="Design a URL shortener architecture.",
        expected_components=["API Gateway", "Key Generator", "Database", "Cache"],
        expected_relationships=["API Gateway -> Cache", "API Gateway -> Database"],
    )
    mock_client = ColabClient(base_url="https://example.ngrok-free.app", api_key="k")

    # 1. Random / non-architectural drawing -> 0/100
    random_diag = DiagramInterpretation(
        is_meaningful_diagram=False,
        visual_evidence="Random squiggly lines with no labels.",
        components_detected=[],
        relationships_detected=[],
        confidence="low",
        uncertainty_reason="No technical components present.",
    )
    ev_random = await evaluate_architecture(arch_q, random_diag, "Systems", mock_client)
    assert ev_random.total_score == 0
    assert ev_random.evaluation_status == "completed"

    # 2. Irrelevant drawing (model tries to inflate score to 88) -> capped by coverage grounding
    mock_client.evaluate_architecture_diagram = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Required Components", "score": 90, "evidence": "Boxes drawn", "notes": ""},
                {"criterion": "Component Naming Accuracy", "score": 88, "evidence": "Labels present", "notes": ""},
                {"criterion": "Component Relationships", "score": 85, "evidence": "Some lines", "notes": ""},
                {"criterion": "Data Flow Direction", "score": 88, "evidence": "Flow", "notes": ""},
                {"criterion": "Architectural Correctness", "score": 90, "evidence": "Good", "notes": ""},
            ],
            "feedback": "Looks nice.",
            "strengths": ["Neat"],
            "improvements": [],
        }
    )
    irrelevant_diag = DiagramInterpretation(
        is_meaningful_diagram=True,
        components_detected=["Random Box", "Doodle"],
        relationships_detected=[],
        confidence="medium",
    )
    ev_irrel = await evaluate_architecture(arch_q, irrelevant_diag, "Systems", mock_client)
    assert ev_irrel.total_score is not None and ev_irrel.total_score <= 25

    # 3. Submission-only coding: boilerplate rejected with 0; valid code scored statically
    code_q = AssessmentQuestion(
        question_id="q_code",
        assessment_type="coding",
        required_input_type="code",
        question="Return sum of list.",
        starter_code="def total(nums):\n    pass",
    )
    ev_stub = await evaluate_coding(
        code_q,
        "def total(nums):\n    pass",
        CodeExecutionResult(execution_enabled=False, execution_status="sandbox_unavailable", sandbox_mode="disabled"),
        "Python",
        mock_client,
        submission_only=True,
    )
    assert ev_stub.total_score == 0

    mock_client.evaluate_coding_solution = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "AI-Estimated Logic & Requirement Coverage", "score": 90, "evidence": "Uses sum(nums)", "notes": ""},
                {"criterion": "Syntax & Edge-Case Handling", "score": 80, "evidence": "Valid Python", "notes": ""},
                {"criterion": "Algorithmic Complexity", "score": 90, "evidence": "O(n) time", "notes": ""},
                {"criterion": "Code Readability & Structure", "score": 85, "evidence": "Clean function", "notes": ""},
            ],
            "feedback": "Accurate static implementation.",
            "strengths": ["Concise O(n) loop"],
            "improvements": ["Add type hints"],
        }
    )
    ev_good_code = await evaluate_coding(
        code_q,
        "def total(nums):\n    return sum(nums)",
        CodeExecutionResult(execution_enabled=False, execution_status="sandbox_unavailable", sandbox_mode="disabled"),
        "Python",
        mock_client,
        submission_only=True,
    )
    assert ev_good_code.evaluation_status == "completed"
    assert ev_good_code.total_score == 86
    assert "not executed" in ev_good_code.uncertainty_notes[0].lower()

    # 4. Written question completeness rejects raw JSON leakage and architecture inside creative_writing
    bad_json_q = AssessmentQuestion(
        question_id="q_w1",
        assessment_type="written_expression",
        required_input_type="text",
        question='Write a story {"rubric": [{"name": "Clarity", "weight": 100}]}',
        writing_subtype="creative_writing",
    )
    with pytest.raises(ValueError, match="metadata leakage"):
        main._validate_generated_question_completeness(bad_json_q)

    bad_subtype_q = AssessmentQuestion(
        question_id="q_w2",
        assessment_type="written_expression",
        required_input_type="text",
        question="Draw a system architecture diagram for microservices.",
        writing_subtype="creative_writing",
    )
    with pytest.raises(ValueError, match="Creative writing"):
        main._validate_generated_question_completeness(bad_subtype_q)


def test_skip_question_workflow_and_duplicate_guards(client, monkeypatch):
    """Verify Skip Question stops timer, awards no score, prevents duplicate skip/submit, and appears in final report."""
    mock_client = ColabClient(base_url="https://example.ngrok-free.app", api_key="test-key")

    async def fake_gen_q(**kwargs):
        sec = kwargs["assessment_type"]
        if sec == "coding":
            return {
                "question": "Implement double(x).",
                "topic": "Basics",
                "difficulty": "easy",
                "time_limit_seconds": 300,
                "function_name": "double",
                "starter_code": "def double(x):\n    pass",
                "test_cases": [{"input": "[2]", "expected_output": "4", "description": "d"}],
                "rubric": [{"name": "Logic", "description": "Correct", "weight": 100}],
            }
        return {
            "question": "Tell me about teamwork.",
            "topic": "Teamwork",
            "difficulty": "easy",
            "time_limit_seconds": 300,
            "rubric": [{"name": "Clarity", "description": "Clear", "weight": 100}],
        }

    mock_client.generate_assessment_question = fake_gen_q
    mock_client.evaluate_hr_response = AsyncMock(
        return_value={
            "criterion_scores": [
                {"criterion": "Relevance to Question", "score": 80, "evidence": "On topic", "notes": ""},
                {"criterion": "Clarity & Structure", "score": 80, "evidence": "Clear", "notes": ""},
                {"criterion": "Completeness", "score": 80, "evidence": "Complete", "notes": ""},
                {"criterion": "Use of Examples", "score": 80, "evidence": "Example given", "notes": ""},
                {"criterion": "Communication Effectiveness", "score": 80, "evidence": "Clear", "notes": ""},
            ],
            "feedback": "Good response.",
            "strengths": ["Clear"],
            "improvements": ["More detail"],
        }
    )
    mock_client.synthesize_structured_report = AsyncMock(
        return_value={
            "summary": "Candidate skipped coding and completed HR.",
            "technical_feedback": "Coding was skipped.",
            "communication_feedback": "Clear HR response.",
            "missing_skills": [],
            "strengths": ["Communication"],
            "areas_for_improvement": ["Complete coding section"],
        }
    )
    monkeypatch.setattr(main, "colab_client", mock_client)

    anon = TestClient(main.app)
    tok = anon.post("/api/auth/login", json={"identifier": "cand_002", "password": "Candidate@123"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}

    sid = anon.post("/api/candidate/start", headers=h).json()["session_id"]
    # Use internal helper to create a 2-question plan (coding + hr)
    plan_res = client.post(
        f"/api/sessions/{sid}/plan",
        json={"section_order": ["coding", "hr_behavioral"], "section_counts": {"coding": 1, "hr_behavioral": 1}, "difficulty": "easy"},
    )
    assert plan_res.status_code == 200

    # Start q_001 and skip it
    cq1 = anon.get(f"/api/sessions/{sid}/current-question", headers=h).json()
    assert cq1["current_question"]["question_id"] == "q_001"
    skip1 = anon.post(f"/api/sessions/{sid}/questions/q_001/skip", headers=h)
    assert skip1.status_code == 200
    assert skip1.json()["timing_status"] == "skipped"
    assert skip1.json()["status_message"] == "Question skipped."

    # Duplicate skip or submit on q_001 rejected with 409
    assert anon.post(f"/api/sessions/{sid}/questions/q_001/skip", headers=h).status_code == 409
    assert anon.post(
        f"/api/sessions/{sid}/questions/q_001/submit",
        headers=h,
        json={"question_id": "q_001", "assessment_type": "coding", "input_type": "code", "code": "def double(x): return x*2"},
    ).status_code == 409

    # Refresh advances to q_002
    cq2 = anon.get(f"/api/sessions/{sid}/current-question", headers=h).json()
    assert cq2["current_question"]["question_id"] == "q_002"

    # Complete HR question
    sub2 = anon.post(
        f"/api/sessions/{sid}/questions/q_002/submit",
        headers=h,
        json={
            "question_id": "q_002",
            "assessment_type": "hr_behavioral",
            "input_type": "voice",
            "transcript": "I collaborated closely with my team to deliver on schedule.",
            "webcam_active": True,
        },
    )
    assert sub2.status_code == 200

    # Final report reflects skipped coding question with no fabricated score
    rep = anon.post(f"/api/sessions/{sid}/structured-report", headers=h)
    assert rep.status_code == 200
    rep_data = rep.json()
    assert rep_data["skipped_count"] == 1
    assert rep_data["categories"][0]["status"] == "skipped"
    assert rep_data["categories"][0]["score"] is None
    assert rep_data["categories"][1]["status"] == "completed"
    assert rep_data["categories"][1]["score"] == 80




