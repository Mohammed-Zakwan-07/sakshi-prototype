import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

from config import get_settings
from database import Database
from schemas.interview import (
    ASSESSMENT_TO_INPUT_TYPE,
    AnswerEvaluation,
    AnswerSubmitRequest,
    AssessmentQuestion,
    AuthResponse,
    CandidateAnalysis,
    CandidateDashboardResponse,
    CandidateProfileInfo,
    CodeExecutionResult,
    CodeRunRequest,
    ColabHealthResponse,
    DiagramAnalysisResponse,
    DiagramInterpretation,
    DraftSaveRequest,
    FinalReport,
    FrameAnalysisResponse,
    InterviewPlan,
    InterviewPlanConfig,
    LoginRequest,
    MonitoringEvent,
    MonitoringIngestRequest,
    MonitoringSummary,
    QuestionResponse,
    StructuredAnswerSubmission,
    StructuredFinalReport,
    TimeoutSubmissionRequest,
    TranscriptionResponse,
    WebcamConsentRequest,
    WebcamObservationEvent,
    WebcamObservationIngest,
)
from services.auth_service import load_candidates_file, verify_password
from services.code_sandbox import CodeSandboxService
from services.colab_client import ColabClient, ColabConnectionError
from services.evaluators import (
    evaluate_architecture,
    evaluate_coding,
    evaluate_hr_voice,
    evaluate_written_expression,
)
from services.observation_service import aggregate_observations
from services.pdf_service import extract_text_from_pdf
from services.report_service import build_structured_report
from services.speech_metrics import compute_speech_metrics

settings = get_settings()
logger = logging.getLogger("sakshi.backend")
db = Database(settings.database_path)
colab_client = ColabClient(
    base_url=settings.colab_base_url,
    api_key=settings.colab_api_key,
    timeout_seconds=settings.request_timeout_seconds,
)
code_sandbox = CodeSandboxService(settings)

app = FastAPI(
    title="SAKSHI AI Interview Platform — Local Backend",
    version="2.0.0",
    description="Local orchestration API (FastAPI + SQLite + PyMuPDF) enforcing structured assessment modes and forwarding AI inference to Google Colab.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ColabConnectionError)
async def colab_error_handler(_request: Request, exc: ColabConnectionError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


def _sync_candidates(target_db: Database) -> None:
    for item in load_candidates_file(settings.candidates_file):
        cid = str(item.get("candidate_id", "")).strip()
        email = str(item.get("email", "")).strip()
        pwd_hash = str(item.get("password_hash", "")).strip()
        name = str(item.get("candidate_name", "")).strip()
        role = str(item.get("job_title", "")).strip()
        jd = str(item.get("jd_text", "")).strip()
        resume = str(item.get("resume_text", "")).strip()
        if cid and email and pwd_hash and name and role and jd and resume:
            target_db.upsert_candidate(cid, email, pwd_hash, name, role, jd, resume)


_sync_candidates(db)


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


def _resolve_actor(request: Request) -> Tuple[str, Optional[Dict[str, Any]]]:
    token = _extract_bearer_token(request.headers.get("authorization"))
    if token:
        _sync_candidates(db)
        candidate = db.get_candidate_by_token(token)
        if not candidate:
            raise HTTPException(status_code=401, detail="Invalid or expired candidate session. Please log in again.")
        return ("candidate", candidate)

    internal_key = request.headers.get("x-internal-key")
    if settings.internal_api_key and internal_key and secrets.compare_digest(internal_key, settings.internal_api_key):
        return ("internal", None)

    raise HTTPException(status_code=401, detail="Authentication required. Please log in.")


def _authorize_session(session_id: str, request: Request) -> Tuple[Dict[str, Any], str, Optional[Dict[str, Any]]]:
    actor_type, candidate = _resolve_actor(request)
    session = _get_session_or_404(session_id)
    if actor_type == "candidate":
        if not session.get("candidate_id") or session["candidate_id"] != candidate["candidate_id"]:
            raise HTTPException(status_code=403, detail="Access denied for this interview session.")
    return session, actor_type, candidate


def _sanitize_question_for_candidate(raw_q: Dict[str, Any], draft: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    q = dict(raw_q)
    q["rubric"] = []
    q["expected_components"] = []
    q["expected_relationships"] = []
    q["test_cases"] = [tc for tc in (q.get("test_cases") or []) if not tc.get("is_hidden")]
    if draft is not None:
        q["draft"] = draft
    return q


def _sanitize_session_for_candidate(session: Dict[str, Any]) -> Dict[str, Any]:
    plan = session.get("interview_plan")
    sanitized_plan = None
    if isinstance(plan, dict):
        sanitized_plan = {
            "plan_id": plan.get("plan_id"),
            "section_order": plan.get("section_order", []),
            "section_counts": plan.get("section_counts", {}),
            "questions": [_sanitize_question_for_candidate(q) for q in plan.get("questions", [])],
            "created_at": plan.get("created_at"),
        }

    sanitized_turns = [
        {
            "id": t.get("id"),
            "question_id": t.get("question_id"),
            "assessment_type": t.get("assessment_type"),
            "required_input_type": t.get("required_input_type"),
            "question": t.get("question"),
            "topic": t.get("topic"),
            "timing_status": t.get("timing_status"),
            "created_at": t.get("created_at"),
        }
        for t in session.get("turns", [])
    ]

    is_completed = session.get("status") == "completed" and session.get("report") is not None
    return {
        "id": session["id"],
        "candidate_id": session.get("candidate_id"),
        "candidate_name": session.get("candidate_name"),
        "job_title": session.get("job_title"),
        "status": session.get("status"),
        "interview_plan": sanitized_plan,
        "turns": sanitized_turns,
        "question_timings": session.get("question_timings") or {},
        "monitoring_summary": session.get("monitoring_summary"),
        "drafts": session.get("drafts") or {},
        "webcam_consent": session.get("webcam_consent"),
        "observations": session.get("observations"),
        "report": session.get("report") if is_completed else None,
        "created_at": session.get("created_at"),
        "updated_at": session.get("updated_at"),
    }


def _ensure_question_started(session: Dict[str, Any], q: Dict[str, Any]) -> Dict[str, Any]:
    qid = q["question_id"]
    limit = int(q.get("time_limit_seconds") or 900)
    timings = dict(session.get("question_timings") or {})
    now = datetime.now(timezone.utc)
    if qid not in timings:
        deadline = now + timedelta(seconds=limit)
        timings[qid] = {
            "started_at": now.isoformat(),
            "deadline_at": deadline.isoformat(),
            "time_limit_seconds": limit,
            "submitted_at": None,
            "elapsed_seconds": None,
            "timing_status": "in_progress",
        }
        db.save_question_timings(session["id"], timings)
    rec = timings[qid]
    deadline_dt = datetime.fromisoformat(rec["deadline_at"])
    remaining = max(0, int((deadline_dt - now).total_seconds()))
    return {
        **rec,
        "remaining_seconds": remaining,
        "server_now_iso": now.isoformat(),
    }


def _finalize_question_timing(
    session: Dict[str, Any],
    question: AssessmentQuestion,
    submitted_at: datetime,
    force_timeout: bool = False,
    override_status: Optional[str] = None,
) -> str:
    qid = question.question_id
    timings = dict(session.get("question_timings") or {})
    rec = dict(timings.get(qid) or {})
    if not rec.get("started_at"):
        rec["started_at"] = submitted_at.isoformat()
        rec["deadline_at"] = (submitted_at + timedelta(seconds=question.time_limit_seconds)).isoformat()
        rec["time_limit_seconds"] = question.time_limit_seconds
    started_dt = datetime.fromisoformat(rec["started_at"])
    deadline_dt = datetime.fromisoformat(rec["deadline_at"])
    elapsed = max(0.0, round((submitted_at - started_dt).total_seconds(), 1))
    if override_status:
        timing_status = override_status
    elif force_timeout:
        timing_status = "timed_out"
    elif submitted_at > deadline_dt:
        timing_status = "late"
    else:
        timing_status = "on_time"
    rec["submitted_at"] = submitted_at.isoformat()
    rec["elapsed_seconds"] = elapsed
    rec["timing_status"] = timing_status
    timings[qid] = rec
    db.save_question_timings(session["id"], timings)
    return timing_status


def _is_interview_fully_answered(session: Dict[str, Any]) -> bool:
    plan = session.get("interview_plan") or {}
    planned = plan.get("questions") or []
    if not planned:
        return False
    planned_ids = {q.get("question_id") for q in planned if q.get("question_id")}
    answered_ids = {t.get("question_id") for t in session.get("turns", []) if t.get("question_id")}
    return bool(planned_ids) and planned_ids.issubset(answered_ids)


async def _resolve_text_or_pdf(text_value: Optional[str], file: Optional[UploadFile], label: str) -> str:
    if file is not None and file.filename:
        raw_bytes = await file.read()
        if file.filename.lower().endswith(".pdf") or (file.content_type == "application/pdf"):
            extracted = extract_text_from_pdf(raw_bytes)
            if not extracted:
                raise HTTPException(status_code=400, detail=f"Could not extract text from {label} PDF.")
            return extracted
        decoded = raw_bytes.decode("utf-8", errors="ignore").strip()
        if decoded:
            return decoded
    if text_value and text_value.strip():
        return text_value.strip()
    raise HTTPException(status_code=400, detail=f"Please provide {label} as a PDF file or text.")


def _get_session_or_404(session_id: str) -> Dict[str, Any]:
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")
    return session


def _find_plan_question(session: Dict[str, Any], question_id: str) -> AssessmentQuestion:
    plan = session.get("interview_plan")
    if not plan or not plan.get("questions"):
        raise HTTPException(
            status_code=400,
            detail="Interview plan has not been generated for this session yet.",
        )
    for raw_q in plan["questions"]:
        if raw_q.get("question_id") == question_id:
            return AssessmentQuestion(**raw_q)
    raise HTTPException(status_code=404, detail=f"Question '{question_id}' not found in interview plan.")


@app.get("/api/health", response_model=ColabHealthResponse)
async def health_check():
    colab_status = await colab_client.check_health()
    return ColabHealthResponse(local_backend="ok", **colab_status)


@app.get("/api/config")
async def get_platform_config():
    return {
        "section_order": settings.section_order_list,
        "section_counts": settings.section_counts_dict,
        "default_difficulty": settings.default_difficulty,
        "code_sandbox_mode": code_sandbox.mode,
        "code_sandbox_enabled": code_sandbox.mode != "disabled",
    }


@app.post("/api/auth/login", response_model=AuthResponse)
async def candidate_login(payload: LoginRequest):
    _sync_candidates(db)
    candidate = db.get_candidate_by_identifier(payload.identifier)
    if not candidate or not verify_password(payload.password, candidate["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid candidate ID/email or password.")
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=settings.auth_token_ttl_hours)).isoformat()
    db.create_auth_token(token, candidate["candidate_id"], expires_at)
    return AuthResponse(
        token=token,
        candidate=CandidateProfileInfo(
            candidate_id=candidate["candidate_id"],
            email=candidate["email"],
            candidate_name=candidate["candidate_name"],
            job_title=candidate["job_title"],
        ),
    )


@app.post("/api/auth/logout")
async def candidate_logout(request: Request):
    token = _extract_bearer_token(request.headers.get("authorization"))
    if token:
        db.delete_auth_token(token)
    return {"logged_out": True}


def _build_dashboard_payload(candidate: Dict[str, Any]) -> CandidateDashboardResponse:
    session = db.get_latest_session_for_candidate(candidate["candidate_id"])
    completed_count = 0
    total_questions = 0
    status_label = "Not Started"
    session_id = None
    if session:
        session_id = session["id"]
        plan = session.get("interview_plan") or {}
        planned = plan.get("questions") or []
        total_questions = len(planned)
        answered_ids = {t.get("question_id") for t in session.get("turns", []) if t.get("question_id")}
        completed_count = len(answered_ids)
        if session.get("status") == "completed" or (total_questions > 0 and completed_count >= total_questions):
            status_label = "Completed"
        elif session.get("interview_plan") or completed_count > 0 or session.get("status") in ("planned", "interviewing", "analyzed"):
            status_label = "In Progress"

    return CandidateDashboardResponse(
        candidate=CandidateProfileInfo(
            candidate_id=candidate["candidate_id"],
            email=candidate["email"],
            candidate_name=candidate["candidate_name"],
            job_title=candidate["job_title"],
        ),
        session_id=session_id,
        interview_status=status_label,  # type: ignore[arg-type]
        completed_count=completed_count,
        total_questions=total_questions,
        instructions=[
            "The interview consists of 4 sections: Coding, HR & Behavioural (Voice), System Architecture (Diagram), and Written Expression.",
            "Webcam and microphone access are mandatory. Keep your camera active throughout the interview.",
            "Each question has a dedicated countdown timer. Unsubmitted questions auto-finalise when time expires.",
            "Stay on the active interview browser tab. Tab switches and window departures are recorded.",
            "Once submitted, answers cannot be edited. Final evaluation is available only after completing all sections.",
        ],
    )


@app.get("/api/auth/me", response_model=CandidateDashboardResponse)
async def get_authenticated_candidate(request: Request):
    actor_type, candidate = _resolve_actor(request)
    if actor_type != "candidate" or not candidate:
        raise HTTPException(status_code=403, detail="Candidate authentication required.")
    return _build_dashboard_payload(candidate)


@app.post("/api/candidate/start")
async def start_or_resume_candidate_interview(request: Request):
    actor_type, candidate = _resolve_actor(request)
    if actor_type != "candidate" or not candidate:
        raise HTTPException(status_code=403, detail="Candidate authentication required.")

    existing = db.get_latest_session_for_candidate(candidate["candidate_id"])
    if existing:
        session = existing
    else:
        session_id = uuid.uuid4().hex[:12]
        session = db.create_session(
            session_id=session_id,
            candidate_name=candidate["candidate_name"],
            jd_text=candidate["jd_text"],
            resume_text=candidate["resume_text"],
            candidate_id=candidate["candidate_id"],
            job_title=candidate["job_title"],
        )

    # Optionally enrich internal resume/JD suitability silently (never fail start if offline, never expose to candidate)
    if not session.get("analysis"):
        try:
            raw_analysis = await colab_client.analyze_candidate(session["jd_text"], session["resume_text"])
            validated = CandidateAnalysis(**raw_analysis)
            db.update_analysis(session["id"], validated.model_dump())
            session = _get_session_or_404(session["id"])
        except Exception as exc:
            logger.info("Background candidate analysis skipped/deferred for session %s: %s", session["id"], exc)

    return {
        "session_id": session["id"],
        "status": session["status"],
        "candidate_name": session["candidate_name"],
        "job_title": session.get("job_title") or candidate["job_title"],
        "has_plan": bool((session.get("interview_plan") or {}).get("questions")),
    }


@app.get("/api/sessions")
async def list_sessions(request: Request):
    actor_type, _ = _resolve_actor(request)
    if actor_type != "internal":
        raise HTTPException(status_code=403, detail="Session listing is restricted.")
    return {"sessions": db.list_sessions()}


@app.post("/api/sessions/upload")
async def upload_session(
    request: Request,
    candidate_name: str = Form(default="Candidate"),
    jd_text: Optional[str] = Form(default=None),
    resume_text: Optional[str] = Form(default=None),
    jd_file: Optional[UploadFile] = File(default=None),
    resume_file: Optional[UploadFile] = File(default=None),
):
    actor_type, _ = _resolve_actor(request)
    if actor_type != "internal":
        raise HTTPException(status_code=403, detail="Manual resume/JD upload is disabled for candidates.")
    resolved_jd = await _resolve_text_or_pdf(jd_text, jd_file, "Job Description")
    resolved_resume = await _resolve_text_or_pdf(resume_text, resume_file, "Resume")

    session_id = uuid.uuid4().hex[:12]
    session = db.create_session(
        session_id=session_id,
        candidate_name=candidate_name.strip() or "Candidate",
        jd_text=resolved_jd,
        resume_text=resolved_resume,
    )
    return session


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if actor_type == "candidate":
        return _sanitize_session_for_candidate(session)
    return session


@app.post("/api/sessions/{session_id}/analyze", response_model=CandidateAnalysis)
async def analyze_session(session_id: str, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if actor_type == "candidate":
        raise HTTPException(status_code=403, detail="Candidate analysis is not accessible to candidates.")
    result = await colab_client.analyze_candidate(session["jd_text"], session["resume_text"])
    try:
        validated = CandidateAnalysis(**result)
    except ValidationError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"AI candidate analysis returned invalid schema: {exc.errors()}",
        ) from exc
    db.update_analysis(session_id, validated.model_dump())
    return validated


# --- Structured Interview Orchestration Routes ---


def _validate_generated_question_completeness(q: AssessmentQuestion) -> None:
    """Verify category-specific structural requirements without inventing missing fields."""
    q_text = (q.question or "").strip()
    q_low = q_text.lower()
    for marker in ('"rubric"', '"word_limit"', '"time_limit_seconds"', '"difficulty":', '{"question"', "```json", "```"):
        if marker in q_low or (q_text.startswith("{") and q_text.endswith("}")):
            raise ValueError(f"Generated question contains raw JSON or metadata leakage ({marker}).")
    if q.assessment_type == "coding":
        if not q.test_cases:
            raise ValueError("Coding question must include at least one test case.")
        if not (q.starter_code and q.starter_code.strip()):
            raise ValueError("Coding question must include starter_code.")
    elif q.assessment_type == "architecture":
        if len(q.expected_components) < 2:
            raise ValueError("Architecture question must list at least 2 expected_components.")
    elif q.assessment_type == "written_expression":
        if not q.writing_subtype:
            raise ValueError("Written expression question must specify writing_subtype.")
        if q.writing_subtype == "creative_writing":
            arch_terms = ("architecture diagram", "draw a diagram", "system architecture", "expected_components", "microservices diagram")
            if any(t in q_low for t in arch_terms):
                raise ValueError("Creative writing prompt must not ask for a system architecture diagram.")


class SingleQuestionPlanRequest(BaseModel):
    assessment_type: str
    difficulty: str = "medium"
    question_index: int = 1
    existing_questions: List[str] = []


class CommitPlanRequest(BaseModel):
    config: InterviewPlanConfig
    questions: List[AssessmentQuestion]


async def _generate_single_question(
    session: Dict[str, Any],
    section: str,
    qid: str,
    difficulty: str,
    skills: List[str],
    existing_prompts: List[str],
    max_attempts: int = 2,
) -> AssessmentQuestion:
    expected_input = ASSESSMENT_TO_INPUT_TYPE[section]
    last_err: Optional[Exception] = None
    validation_feedback: Optional[str] = None

    for attempt in range(max_attempts):
        try:
            kwargs: Dict[str, Any] = {
                "jd_text": session["jd_text"],
                "resume_text": session["resume_text"],
                "skills": skills[:10],
                "assessment_type": section,
                "difficulty": difficulty,
                "existing_questions": existing_prompts,
            }
            if validation_feedback:
                kwargs["validation_feedback"] = validation_feedback

            raw = await colab_client.generate_assessment_question(**kwargs)
            if not isinstance(raw, dict):
                raise ValueError("Model returned non-object JSON for question.")
            raw["question_id"] = qid
            raw["assessment_type"] = section
            raw["required_input_type"] = expected_input
            if "difficulty" not in raw or raw["difficulty"] not in ("easy", "medium", "hard"):
                raw["difficulty"] = difficulty
            candidate_q = AssessmentQuestion(**raw)
            _validate_generated_question_completeness(candidate_q)
            return candidate_q
        except ColabConnectionError as exc:
            if exc.upstream_status_code != 422:
                raise
            last_err = exc
            validation_feedback = exc.message[:500]
            logger.warning(
                "Colab rejected generated question schema (section=%s, attempt=%d/%d): %s",
                section,
                attempt + 1,
                max_attempts,
                exc.message[:250],
            )
        except (ValidationError, ValueError) as exc:
            last_err = exc
            validation_feedback = str(exc)[:500]
            logger.warning(
                "Local Pydantic validation failed for generated question (section=%s, attempt=%d/%d): %s",
                section,
                attempt + 1,
                max_attempts,
                str(exc)[:250],
            )

    raise HTTPException(
        status_code=502,
        detail=(
            f"Failed to generate a valid '{section}' question from Colab Qwen2.5-3B-Instruct "
            f"after {max_attempts} attempts: {last_err}. No fallback question was fabricated; please retry."
        ),
    )


@app.post("/api/sessions/{session_id}/plan/question", response_model=AssessmentQuestion)
async def generate_plan_question(session_id: str, payload: SingleQuestionPlanRequest, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if payload.assessment_type not in ASSESSMENT_TO_INPUT_TYPE:
        raise HTTPException(status_code=400, detail=f"Unsupported assessment_type: {payload.assessment_type}")
    difficulty = (
        settings.default_difficulty
        if actor_type == "candidate"
        else (payload.difficulty if payload.difficulty in ("easy", "medium", "hard") else "medium")
    )
    if difficulty not in ("easy", "medium", "hard"):
        difficulty = "medium"
    analysis = session.get("analysis") or {}
    skills: List[str] = list(analysis.get("recommended_topics", [])) + list(analysis.get("strengths", []))
    qid = f"q_{max(1, payload.question_index):03d}"
    generated = await _generate_single_question(
        session=session,
        section=payload.assessment_type,
        qid=qid,
        difficulty=difficulty,
        skills=skills,
        existing_prompts=payload.existing_questions,
        max_attempts=2,
    )
    pending = dict((session.get("drafts") or {}).get("__pending_plan_questions__") or {})
    pending[qid] = generated.model_dump()
    db.save_draft(session_id, "__pending_plan_questions__", pending)
    if actor_type == "candidate":
        return AssessmentQuestion(**_sanitize_question_for_candidate(generated.model_dump()))
    return generated


@app.post("/api/sessions/{session_id}/plan/commit", response_model=InterviewPlan)
async def commit_interview_plan(session_id: str, payload: CommitPlanRequest, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if not payload.questions:
        raise HTTPException(
            status_code=400,
            detail="Interview configuration produced zero questions. Set at least one section count >= 1.",
        )

    pending = (session.get("drafts") or {}).get("__pending_plan_questions__") or {}
    resolved_questions: List[AssessmentQuestion] = []
    for q in payload.questions:
        server_q_raw = pending.get(q.question_id)
        full_q = AssessmentQuestion(**server_q_raw) if server_q_raw else q
        _validate_generated_question_completeness(full_q)
        resolved_questions.append(full_q)

    if actor_type == "candidate" and not any(q.assessment_type == "hr_behavioral" for q in resolved_questions):
        raise HTTPException(
            status_code=400,
            detail="Interview plan must include at least one mandatory HR & Behavioural voice/webcam question.",
        )

    plan = InterviewPlan(
        plan_id=f"plan_{uuid.uuid4().hex[:8]}",
        section_order=payload.config.section_order,
        section_counts={k: int(v) for k, v in payload.config.section_counts.items()},
        questions=resolved_questions,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    db.save_interview_plan(session_id, payload.config.model_dump(), plan.model_dump())
    if actor_type == "candidate":
        sanitized_qs = [AssessmentQuestion(**_sanitize_question_for_candidate(q.model_dump())) for q in resolved_questions]
        return plan.model_copy(update={"questions": sanitized_qs})
    return plan


@app.post("/api/sessions/{session_id}/plan", response_model=InterviewPlan)
async def create_interview_plan(
    session_id: str,
    request: Request,
    config: Optional[InterviewPlanConfig] = None,
):
    session, actor_type, _ = _authorize_session(session_id, request)

    if actor_type == "candidate":
        resolved_config = InterviewPlanConfig(
            section_order=settings.section_order_list,  # type: ignore[arg-type]
            section_counts=settings.section_counts_dict,  # type: ignore[arg-type]
            difficulty=settings.default_difficulty,  # type: ignore[arg-type]
        )
    else:
        resolved_config = config or InterviewPlanConfig(
            section_order=settings.section_order_list,  # type: ignore[arg-type]
            section_counts=settings.section_counts_dict,  # type: ignore[arg-type]
            difficulty=settings.default_difficulty,  # type: ignore[arg-type]
        )

    if actor_type == "candidate" and resolved_config.section_counts.get("hr_behavioral", 0) < 1:
        resolved_config.section_counts["hr_behavioral"] = 1
        if "hr_behavioral" not in resolved_config.section_order:
            resolved_config.section_order.append("hr_behavioral")

    analysis = session.get("analysis") or {}
    skills: List[str] = list(analysis.get("recommended_topics", [])) + list(analysis.get("strengths", []))

    questions: List[AssessmentQuestion] = []
    existing_prompts: List[str] = []
    q_counter = 1

    for section in resolved_config.section_order:
        count = resolved_config.section_counts.get(section, 1)
        for _ in range(count):
            qid = f"q_{q_counter:03d}"
            q_counter += 1
            generated_question = await _generate_single_question(
                session=session,
                section=section,
                qid=qid,
                difficulty=resolved_config.difficulty,
                skills=skills,
                existing_prompts=existing_prompts,
                max_attempts=2,
            )
            questions.append(generated_question)
            existing_prompts.append(generated_question.question)

    if not questions:
        raise HTTPException(
            status_code=400,
            detail="Interview configuration produced zero questions. Set at least one section count >= 1.",
        )

    plan = InterviewPlan(
        plan_id=f"plan_{uuid.uuid4().hex[:8]}",
        section_order=resolved_config.section_order,
        section_counts={k: int(v) for k, v in resolved_config.section_counts.items()},
        questions=questions,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    db.save_interview_plan(session_id, resolved_config.model_dump(), plan.model_dump())
    if actor_type == "candidate":
        sanitized_qs = [AssessmentQuestion(**_sanitize_question_for_candidate(q.model_dump())) for q in questions]
        return plan.model_copy(update={"questions": sanitized_qs})
    return plan


@app.get("/api/sessions/{session_id}/current-question")
async def get_current_question(session_id: str, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    plan = session.get("interview_plan")
    if not plan or not plan.get("questions"):
        raise HTTPException(
            status_code=404,
            detail="No interview plan found. Generate an interview plan first.",
        )

    questions = plan["questions"]
    answered_ids = {
        t["question_id"] for t in session.get("turns", []) if t.get("question_id")
    }
    next_q = None
    next_index = len(questions)
    for idx, q in enumerate(questions):
        if q.get("question_id") not in answered_ids:
            next_q = q
            next_index = idx
            break

    timing_info = None
    draft_info = None
    if next_q is not None:
        timing_info = _ensure_question_started(session, next_q)
        drafts = session.get("drafts") or {}
        raw_draft = drafts.get(next_q["question_id"])
        if isinstance(raw_draft, dict):
            draft_info = {
                k: v for k, v in raw_draft.items() if k != "diagram_interpretation"
            }
            if "diagram_interpretation" in raw_draft:
                draft_info["diagram_captured"] = True
        if actor_type == "candidate":
            next_q = _sanitize_question_for_candidate(next_q)

    return {
        "session_id": session_id,
        "plan_id": plan.get("plan_id"),
        "section_order": plan.get("section_order", []),
        "total_questions": len(questions),
        "completed_count": len(answered_ids),
        "current_index": next_index,
        "is_interview_complete": next_q is None,
        "current_question": next_q,
        "question_timing": timing_info,
        "draft": draft_info,
        "completed_question_ids": sorted(answered_ids),
        "code_sandbox_enabled": False if actor_type == "candidate" else (code_sandbox.mode != "disabled"),
        "code_sandbox_mode": "submission_only" if actor_type == "candidate" else code_sandbox.mode,
    }


@app.post("/api/sessions/{session_id}/code/run", response_model=CodeExecutionResult)
async def run_coding_tests(session_id: str, payload: CodeRunRequest, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    question = _find_plan_question(session, payload.question_id)
    if question.assessment_type != "coding" or question.required_input_type != "code":
        raise HTTPException(
            status_code=400,
            detail=f"Code execution is only allowed for 'coding' questions, not '{question.assessment_type}'.",
        )
    if actor_type == "candidate":
        return CodeExecutionResult(
            execution_enabled=False,
            execution_status="sandbox_unavailable",
            sandbox_mode="disabled",
            passed_count=0,
            total_count=0,
            test_results=[],
            stdout="",
            stderr="",
            error_message="Live code execution is disabled. Submit your Python solution for AI static code review.",
        )
    return await code_sandbox.execute_python(payload.code, question)


@app.post("/api/sessions/{session_id}/questions/{question_id}/audio", response_model=TranscriptionResponse)
async def transcribe_question_audio(
    session_id: str,
    question_id: str,
    request: Request,
    file: UploadFile = File(...),
):
    session, actor_type, _ = _authorize_session(session_id, request)
    question = _find_plan_question(session, question_id)
    if question.assessment_type != "hr_behavioral" or question.required_input_type != "voice":
        raise HTTPException(
            status_code=400,
            detail=f"Voice recording is only accepted for 'hr_behavioral' questions, not '{question.assessment_type}'.",
        )
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    filename = file.filename or "recording.webm"
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    allowed_ext = {".webm", ".wav", ".mp3", ".mp4", ".m4a", ".ogg", ".flac", ".aac"}
    ctype = (file.content_type or "audio/webm").lower()
    if ext and ext not in allowed_ext and not ctype.startswith("audio/") and "webm" not in ctype:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{ext}'. Supported: {', '.join(sorted(allowed_ext))}.",
        )

    result = await colab_client.transcribe_audio(
        filename=filename,
        content=audio_bytes,
        content_type=file.content_type or "audio/webm",
    )
    metrics = compute_speech_metrics(
        transcript=result.get("text", ""),
        duration_seconds=result.get("duration_seconds"),
        segments=result.get("segments", []),
    )
    existing_draft = dict((session.get("drafts") or {}).get(question_id) or {})
    existing_draft["transcript"] = result.get("text", "")
    existing_draft["speech_metrics"] = metrics.model_dump()
    existing_draft["audio_duration_seconds"] = result.get("duration_seconds")
    db.save_draft(session_id, question_id, existing_draft)

    if actor_type == "candidate":
        return TranscriptionResponse(
            text=result.get("text", ""),
            language=result.get("language", "en"),
            duration_seconds=result.get("duration_seconds"),
            segments=[],
            speech_metrics=None,
        )
    return TranscriptionResponse(**result, speech_metrics=metrics.model_dump())


@app.post("/api/sessions/{session_id}/questions/{question_id}/diagram")
async def interpret_question_diagram(
    session_id: str,
    question_id: str,
    request: Request,
    file: UploadFile = File(...),
):
    session, actor_type, _ = _authorize_session(session_id, request)
    question = _find_plan_question(session, question_id)
    if question.assessment_type != "architecture" or question.required_input_type != "diagram":
        raise HTTPException(
            status_code=400,
            detail=f"Diagram submission is only accepted for 'architecture' questions, not '{question.assessment_type}'.",
        )
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Uploaded diagram image is empty.")

    raw = await colab_client.interpret_diagram(
        filename=file.filename or "diagram.png",
        content=image_bytes,
        content_type=file.content_type or "image/png",
        question=question.question,
        expected_components=question.expected_components,
    )
    try:
        interp = DiagramInterpretation(**raw)
    except ValidationError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Vision model returned invalid diagram interpretation schema: {exc.errors()}",
        ) from exc

    existing_draft = dict((session.get("drafts") or {}).get(question_id) or {})
    existing_draft["diagram_interpretation"] = interp.model_dump()
    db.save_draft(session_id, question_id, existing_draft)

    if actor_type == "candidate":
        return {
            "diagram_captured": True,
            "message": "Diagram captured and ready for submission.",
        }
    return interp


@app.post("/api/sessions/{session_id}/questions/{question_id}/draft")
async def save_question_draft(
    session_id: str,
    question_id: str,
    payload: DraftSaveRequest,
    request: Request,
):
    session, _, _ = _authorize_session(session_id, request)
    _find_plan_question(session, question_id)
    existing = dict((session.get("drafts") or {}).get(question_id) or {})
    if payload.code is not None:
        existing["code"] = payload.code
    if payload.written_text is not None:
        existing["written_text"] = payload.written_text
    if payload.transcript is not None:
        existing["transcript"] = payload.transcript
    if payload.audio_duration_seconds is not None:
        existing["audio_duration_seconds"] = payload.audio_duration_seconds
    existing["updated_at"] = datetime.now(timezone.utc).isoformat()
    db.save_draft(session_id, question_id, existing)
    return {"saved": True, "question_id": question_id}


async def _evaluate_and_save_turn(
    session: Dict[str, Any],
    question: AssessmentQuestion,
    code: Optional[str],
    transcript: Optional[str],
    speech_metrics: Optional[Any],
    audio_duration_seconds: Optional[float],
    diagram_interpretation: Optional[DiagramInterpretation],
    written_text: Optional[str],
    timing_status: str,
    allow_empty_timeout: bool = False,
    submission_only_coding: bool = False,
) -> Dict[str, Any]:
    session_id = session["id"]
    if allow_empty_timeout:
        has_content = False
        if question.assessment_type == "coding":
            has_content = bool(code and code.strip())
        elif question.assessment_type == "hr_behavioral":
            has_content = bool(transcript and re.findall(r"\b[\w']+\b", transcript))
        elif question.assessment_type == "architecture":
            has_content = diagram_interpretation is not None
        elif question.assessment_type == "written_expression":
            has_content = bool(written_text and written_text.strip())

        if not has_content:
            incomplete_eval = {
                "assessment_type": question.assessment_type,
                "question_id": question.question_id,
                "criterion_scores": [],
                "supporting_evidence": {"timed_out": True},
                "total_score": None,
                "max_score": 100,
                "feedback": "Time limit exceeded before an answer was submitted.",
                "strengths": [],
                "improvements": [],
                "evaluation_status": "incomplete",
                "evaluation_method": "Timer Expired (No Submission)",
                "uncertainty_notes": ["Question timed out before candidate submitted a response; score withheld."],
            }
            return db.add_turn(
                session_id=session_id,
                question=question.question,
                topic=question.topic,
                answer="[Timed out — no response submitted]",
                diagram_analysis=None,
                evaluation=incomplete_eval,
                question_id=question.question_id,
                assessment_type=question.assessment_type,
                required_input_type=question.required_input_type,
                question_metadata=question.model_dump(),
                answer_payload={"timed_out": True},
                evaluation_status="incomplete",
                timing_status=timing_status,
            )

    if question.assessment_type == "coding":
        if not code or not code.strip():
            raise HTTPException(status_code=400, detail="Code submission cannot be empty.")
        if submission_only_coding:
            exec_res = CodeExecutionResult(
                execution_enabled=False,
                execution_status="sandbox_unavailable",
                sandbox_mode="disabled",
                passed_count=0,
                total_count=0,
            )
        else:
            exec_res = await code_sandbox.execute_python(code, question)
        evaluation = await evaluate_coding(
            question=question,
            code=code,
            execution_result=exec_res,
            jd_text=session["jd_text"],
            colab_client=colab_client,
            submission_only=submission_only_coding,
        )
        answer_summary = code
        diagram_summary = None
        answer_payload = {
            "code": code,
            "execution_result": exec_res.model_dump(),
        }

    elif question.assessment_type == "hr_behavioral":
        if not transcript or not re.findall(r"\b[\w']+\b", transcript):
            raise HTTPException(
                status_code=400,
                detail="A spoken voice recording with detected speech is required for HR & Behavioural assessment.",
            )
        metrics = speech_metrics or compute_speech_metrics(
            transcript=transcript,
            duration_seconds=audio_duration_seconds,
            segments=[],
        )
        evaluation = await evaluate_hr_voice(
            question=question,
            transcript=transcript.strip(),
            speech_metrics=metrics,
            jd_text=session["jd_text"],
            colab_client=colab_client,
        )
        answer_summary = transcript.strip()
        diagram_summary = None
        answer_payload = {
            "transcript": transcript.strip(),
            "speech_metrics": metrics.model_dump(),
        }

    elif question.assessment_type == "architecture":
        if not diagram_interpretation:
            raise HTTPException(
                status_code=400,
                detail="Diagram interpretation is required. Please submit your drawing on the canvas first.",
            )
        evaluation = await evaluate_architecture(
            question=question,
            diagram_interpretation=diagram_interpretation,
            jd_text=session["jd_text"],
            colab_client=colab_client,
        )
        answer_summary = diagram_interpretation.interpretation_summary or "Diagram submitted"
        diagram_summary = diagram_interpretation.interpretation_summary
        answer_payload = {
            "diagram_interpretation": diagram_interpretation.model_dump(),
        }

    elif question.assessment_type == "written_expression":
        if not written_text or not written_text.strip():
            raise HTTPException(status_code=400, detail="Written response cannot be empty.")
        evaluation = await evaluate_written_expression(
            question=question,
            written_text=written_text.strip(),
            jd_text=session["jd_text"],
            colab_client=colab_client,
        )
        answer_summary = written_text.strip()
        diagram_summary = None
        answer_payload = {
            "written_text": written_text.strip(),
        }

    else:
        raise HTTPException(status_code=400, detail=f"Unsupported assessment_type: {question.assessment_type}")

    return db.add_turn(
        session_id=session_id,
        question=question.question,
        topic=question.topic,
        answer=answer_summary,
        diagram_analysis=diagram_summary,
        evaluation=evaluation.model_dump(),
        question_id=question.question_id,
        assessment_type=question.assessment_type,
        required_input_type=question.required_input_type,
        question_metadata=question.model_dump(),
        answer_payload=answer_payload,
        evaluation_status=evaluation.evaluation_status,
        timing_status=timing_status,
    )


@app.post("/api/sessions/{session_id}/questions/{question_id}/timeout")
async def timeout_structured_question(
    session_id: str,
    question_id: str,
    request: Request,
    payload: Optional[TimeoutSubmissionRequest] = None,
):
    submitted_at = datetime.now(timezone.utc)
    session, actor_type, _ = _authorize_session(session_id, request)
    question = _find_plan_question(session, question_id)

    already = next((t for t in session.get("turns", []) if t.get("question_id") == question_id), None)
    if already:
        if actor_type == "candidate":
            return {
                "id": already["id"],
                "question_id": question_id,
                "assessment_type": question.assessment_type,
                "timing_status": already.get("timing_status") or "timed_out",
                "status_message": "Time limit exceeded — question finalised.",
            }
        return already

    timing_status = _finalize_question_timing(session, question, submitted_at, force_timeout=True)
    draft = dict((session.get("drafts") or {}).get(question_id) or {})

    code = (payload.code if payload and payload.code is not None else draft.get("code"))
    written_text = (payload.written_text if payload and payload.written_text is not None else draft.get("written_text"))
    transcript = (payload.transcript if payload and payload.transcript is not None else draft.get("transcript"))
    audio_dur = (payload.audio_duration_seconds if payload and payload.audio_duration_seconds is not None else draft.get("audio_duration_seconds"))
    raw_diag = draft.get("diagram_interpretation")
    diagram_interp = DiagramInterpretation(**raw_diag) if isinstance(raw_diag, dict) else None
    raw_sm = draft.get("speech_metrics")
    speech_metrics = compute_speech_metrics(transcript or "", audio_dur, []) if (transcript and not raw_sm) else None

    try:
        turn = await _evaluate_and_save_turn(
            session=session,
            question=question,
            code=code,
            transcript=transcript,
            speech_metrics=speech_metrics,
            audio_duration_seconds=audio_dur,
            diagram_interpretation=diagram_interp,
            written_text=written_text,
            timing_status=timing_status,
            allow_empty_timeout=True,
            submission_only_coding=(actor_type == "candidate"),
        )
    except ValueError:
        # If draft evaluation fails at timeout boundary, record incomplete timed-out turn rather than losing advance
        turn = await _evaluate_and_save_turn(
            session=session,
            question=question,
            code=None,
            transcript=None,
            speech_metrics=None,
            audio_duration_seconds=None,
            diagram_interpretation=None,
            written_text=None,
            timing_status=timing_status,
            allow_empty_timeout=True,
        )

    if actor_type == "candidate":
        return {
            "id": turn["id"],
            "question_id": question_id,
            "assessment_type": question.assessment_type,
            "timing_status": timing_status,
            "status_message": "Time limit exceeded — question finalised.",
        }
    return turn


@app.post("/api/sessions/{session_id}/questions/{question_id}/skip")
async def skip_structured_question(
    session_id: str,
    question_id: str,
    request: Request,
):
    skipped_at = datetime.now(timezone.utc)
    session, actor_type, _ = _authorize_session(session_id, request)
    question = _find_plan_question(session, question_id)

    already = next((t for t in session.get("turns", []) if t.get("question_id") == question_id), None)
    if already:
        raise HTTPException(
            status_code=409,
            detail="This question has already been completed or skipped.",
        )

    timing_status = _finalize_question_timing(
        session, question, skipped_at, override_status="skipped"
    )
    skipped_eval = {
        "assessment_type": question.assessment_type,
        "question_id": question_id,
        "criterion_scores": [],
        "supporting_evidence": {"skipped": True},
        "total_score": None,
        "max_score": 100,
        "feedback": "Question skipped by candidate. No evaluation or score was generated.",
        "strengths": [],
        "improvements": [],
        "evaluation_status": "skipped",
        "evaluation_method": "Skipped by Candidate",
        "uncertainty_notes": ["Question was skipped by the candidate; no score awarded."],
    }
    turn = db.add_turn(
        session_id=session_id,
        question=question.question,
        topic=question.topic,
        answer="[Skipped by candidate]",
        diagram_analysis=None,
        evaluation=skipped_eval,
        question_id=question_id,
        assessment_type=question.assessment_type,
        required_input_type=question.required_input_type,
        question_metadata=question.model_dump(),
        answer_payload={"skipped": True},
        evaluation_status="skipped",
        timing_status=timing_status,
    )
    if actor_type == "candidate":
        return {
            "id": turn["id"],
            "question_id": question_id,
            "assessment_type": question.assessment_type,
            "timing_status": "skipped",
            "status_message": "Question skipped.",
        }
    return turn


@app.post("/api/sessions/{session_id}/questions/{question_id}/submit")
async def submit_structured_answer(
    session_id: str,
    question_id: str,
    payload: StructuredAnswerSubmission,
    request: Request,
):
    # Record submission timestamp immediately so AI/sandbox latency never counts against candidate time.
    submitted_at = datetime.now(timezone.utc)
    session, actor_type, _ = _authorize_session(session_id, request)
    question = _find_plan_question(session, question_id)

    if actor_type == "candidate":
        already = next((t for t in session.get("turns", []) if t.get("question_id") == question_id), None)
        if already:
            raise HTTPException(
                status_code=409,
                detail="This question has already been submitted or skipped.",
            )

    if payload.question_id != question.question_id:
        raise HTTPException(status_code=400, detail="Path question_id does not match payload question_id.")
    if payload.assessment_type != question.assessment_type:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Assessment type mismatch: question '{question_id}' is '{question.assessment_type}', "
                f"but submission specified '{payload.assessment_type}'."
            ),
        )
    if payload.input_type != question.required_input_type:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Input format mismatch: '{question.assessment_type}' requires '{question.required_input_type}' "
                f"input, received '{payload.input_type}'."
            ),
        )

    if actor_type == "candidate" and question.assessment_type == "hr_behavioral" and payload.webcam_active is not True:
        raise HTTPException(
            status_code=400,
            detail="Active webcam monitoring is mandatory during the HR & Behavioural voice question.",
        )

    draft = dict((session.get("drafts") or {}).get(question_id) or {})
    diagram_interp = payload.diagram_interpretation
    if diagram_interp is None and isinstance(draft.get("diagram_interpretation"), dict):
        diagram_interp = DiagramInterpretation(**draft["diagram_interpretation"])

    speech_metrics = payload.speech_metrics
    if speech_metrics is None and isinstance(draft.get("speech_metrics"), dict):
        from schemas.interview import SpeechMetrics
        speech_metrics = SpeechMetrics(**draft["speech_metrics"])

    timing_status = _finalize_question_timing(session, question, submitted_at, force_timeout=False)

    try:
        turn = await _evaluate_and_save_turn(
            session=session,
            question=question,
            code=payload.code,
            transcript=payload.transcript,
            speech_metrics=speech_metrics,
            audio_duration_seconds=payload.audio_duration_seconds,
            diagram_interpretation=diagram_interp,
            written_text=payload.written_text,
            timing_status=timing_status,
            allow_empty_timeout=False,
            submission_only_coding=(actor_type == "candidate"),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"AI evaluation returned invalid structured output: {exc}. No score was fabricated; please retry.",
        ) from exc

    if actor_type == "candidate":
        return {
            "id": turn["id"],
            "question_id": question_id,
            "assessment_type": question.assessment_type,
            "timing_status": timing_status,
            "status_message": (
                "Time limit exceeded — answer submitted."
                if timing_status == "late"
                else "Answer submitted successfully."
            ),
        }
    return turn


@app.post("/api/sessions/{session_id}/monitoring", response_model=MonitoringSummary)
async def ingest_monitoring_events(
    session_id: str,
    payload: MonitoringIngestRequest,
    request: Request,
):
    session, _, _ = _authorize_session(session_id, request)
    existing = list(session.get("monitoring_events") or [])
    seen_ids = {e.get("event_id") for e in existing if e.get("event_id")}

    for ev in payload.events:
        ev_dict = ev.model_dump()
        if ev.event_id and ev.event_id in seen_ids:
            continue
        if ev.event_id:
            seen_ids.add(ev.event_id)
        existing.append(ev_dict)

    departures = sum(1 for e in existing if e.get("event_type") in ("tab_hidden", "window_blur"))
    away_total = round(
        sum(float(e.get("duration_away_seconds") or 0.0) for e in existing if e.get("event_type") == "returned"),
        1,
    )
    summary = MonitoringSummary(
        total_departures=departures,
        total_away_seconds=away_total,
        events=[MonitoringEvent(**e) for e in existing],
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    db.save_monitoring(session_id, existing, summary.model_dump())
    return summary


@app.post("/api/sessions/{session_id}/webcam-consent")
async def update_webcam_consent(session_id: str, payload: WebcamConsentRequest, request: Request):
    _authorize_session(session_id, request)
    consent_record = {
        "consent_given": payload.consent_given,
        "reason": payload.reason,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    db.save_webcam_consent(session_id, consent_record)
    if not payload.consent_given:
        db.delete_observations(session_id)
    return consent_record


@app.post("/api/sessions/{session_id}/observations")
async def save_webcam_observations(session_id: str, payload: WebcamObservationIngest, request: Request):
    session, _, _ = _authorize_session(session_id, request)
    consent = session.get("webcam_consent") or {}
    if not consent.get("consent_given"):
        raise HTTPException(
            status_code=403,
            detail="Webcam observation consent has not been granted for this session.",
        )
    existing_raw = (session.get("observations") or {}).get("events", [])
    existing_events = [WebcamObservationEvent(**e) for e in existing_raw]
    summary = aggregate_observations(True, existing_events, payload.events)
    db.save_observations(session_id, summary.model_dump())
    return summary


@app.delete("/api/sessions/{session_id}/observations")
async def delete_webcam_observations(session_id: str, request: Request):
    _authorize_session(session_id, request)
    db.delete_observations(session_id)
    return {"deleted": True}


@app.post("/api/sessions/{session_id}/structured-report", response_model=StructuredFinalReport)
async def generate_structured_report(session_id: str, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if actor_type == "candidate":
        if not _is_interview_fully_answered(session):
            raise HTTPException(
                status_code=403,
                detail="Final report is only available after all assessment sections are completed.",
            )
        if session.get("status") == "completed" and session.get("report"):
            return StructuredFinalReport(**session["report"])
    try:
        report = await build_structured_report(session, colab_client)
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to synthesize valid structured report: {exc}",
        ) from exc
    db.update_report(session_id, report.model_dump())
    return report


@app.get("/api/sessions/{session_id}/report", response_model=StructuredFinalReport)
async def get_structured_report(session_id: str, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if actor_type == "candidate" and not _is_interview_fully_answered(session):
        raise HTTPException(
            status_code=403,
            detail="Final report is only available after all assessment sections are completed.",
        )
    if not session.get("report") or session.get("status") != "completed":
        raise HTTPException(
            status_code=409,
            detail="Your final evaluation report is still being prepared.",
        )
    return StructuredFinalReport(**session["report"])


# --- Existing Legacy Routes (Restricted to Internal Tooling) ---


@app.post("/api/sessions/{session_id}/question", response_model=QuestionResponse)
async def next_question(session_id: str, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if actor_type != "internal":
        raise HTTPException(status_code=403, detail="Legacy endpoint restricted.")
    history = [
        {"question": t["question"], "answer": t["answer"]}
        for t in session["turns"]
    ]
    result = await colab_client.generate_question(
        jd_text=session["jd_text"],
        resume_text=session["resume_text"],
        history=history,
        question_count=len(history),
    )
    return QuestionResponse(**result)


@app.post("/api/sessions/{session_id}/answer")
async def submit_answer(session_id: str, payload: AnswerSubmitRequest, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if actor_type != "internal":
        raise HTTPException(status_code=403, detail="Legacy endpoint restricted.")
    eval_raw = await colab_client.evaluate_answer(
        question=payload.question,
        answer_text=payload.answer_text,
        jd_text=session["jd_text"],
        diagram_analysis=payload.diagram_analysis,
    )
    evaluation = AnswerEvaluation(**eval_raw)
    turn = db.add_turn(
        session_id=session_id,
        question=payload.question,
        topic=payload.topic,
        answer=payload.answer_text,
        diagram_analysis=payload.diagram_analysis,
        evaluation=evaluation.model_dump(),
    )
    return turn


@app.post("/api/sessions/{session_id}/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio(session_id: str, request: Request, file: UploadFile = File(...)):
    _authorize_session(session_id, request)
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    filename = file.filename or "recording.webm"
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    allowed_ext = {".webm", ".wav", ".mp3", ".mp4", ".m4a", ".ogg", ".flac", ".aac"}
    ctype = (file.content_type or "audio/webm").lower()
    if ext and ext not in allowed_ext and not ctype.startswith("audio/") and "webm" not in ctype:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{ext}'. Supported: {', '.join(sorted(allowed_ext))}.",
        )

    result = await colab_client.transcribe_audio(
        filename=filename,
        content=audio_bytes,
        content_type=file.content_type or "audio/webm",
    )
    metrics = compute_speech_metrics(
        transcript=result.get("text", ""),
        duration_seconds=result.get("duration_seconds"),
        segments=result.get("segments", []),
    )
    return TranscriptionResponse(**result, speech_metrics=metrics.model_dump())


@app.post("/api/sessions/{session_id}/diagram", response_model=DiagramAnalysisResponse)
async def analyze_diagram(
    session_id: str,
    request: Request,
    file: UploadFile = File(...),
    context: str = Form(default=""),
):
    session, actor_type, _ = _authorize_session(session_id, request)
    if actor_type != "internal":
        raise HTTPException(status_code=403, detail="Legacy endpoint restricted.")
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Uploaded diagram image is empty.")

    result = await colab_client.analyze_diagram(
        filename=file.filename or "diagram.png",
        content=image_bytes,
        content_type=file.content_type or "image/png",
        context=context,
    )
    return DiagramAnalysisResponse(**result)


@app.post("/api/sessions/{session_id}/frame", response_model=FrameAnalysisResponse)
async def analyze_frame(session_id: str, request: Request, file: UploadFile = File(...)):
    session, _, _ = _authorize_session(session_id, request)
    frame_bytes = await file.read()
    if not frame_bytes:
        raise HTTPException(status_code=400, detail="Uploaded frame is empty.")

    result = await colab_client.analyze_frame(
        filename=file.filename or "frame.jpg",
        content=frame_bytes,
        content_type=file.content_type or "image/jpeg",
    )
    validated = FrameAnalysisResponse(**result)
    consent = session.get("webcam_consent") or {}
    if consent.get("consent_given", True):
        db.append_frame_note(session_id, validated.engagement_note)
    return validated


@app.post("/api/sessions/{session_id}/report", response_model=FinalReport)
async def generate_report(session_id: str, request: Request):
    session, actor_type, _ = _authorize_session(session_id, request)
    if actor_type != "internal":
        raise HTTPException(status_code=403, detail="Legacy endpoint restricted.")
    qa_history = [
        {
            "question": t["question"],
            "answer": t["answer"],
            "score": (t["evaluation"] or {}).get("score"),
        }
        for t in session["turns"]
    ]
    result = await colab_client.generate_final_report(
        jd_text=session["jd_text"],
        resume_text=session["resume_text"],
        qa_history=qa_history,
        frame_summaries=session.get("frame_notes", []),
    )
    validated = FinalReport(**result)
    db.update_report(session_id, validated.model_dump())
    return validated
