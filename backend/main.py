import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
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
    CandidateAnalysis,
    CodeExecutionResult,
    CodeRunRequest,
    ColabHealthResponse,
    DiagramAnalysisResponse,
    DiagramInterpretation,
    FinalReport,
    FrameAnalysisResponse,
    InterviewPlan,
    InterviewPlanConfig,
    QuestionResponse,
    StructuredAnswerSubmission,
    StructuredFinalReport,
    TranscriptionResponse,
    WebcamConsentRequest,
    WebcamObservationEvent,
    WebcamObservationIngest,
)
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


@app.get("/api/sessions")
async def list_sessions():
    return {"sessions": db.list_sessions()}


@app.post("/api/sessions/upload")
async def upload_session(
    candidate_name: str = Form(default="Candidate"),
    jd_text: Optional[str] = Form(default=None),
    resume_text: Optional[str] = Form(default=None),
    jd_file: Optional[UploadFile] = File(default=None),
    resume_file: Optional[UploadFile] = File(default=None),
):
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
async def get_session(session_id: str):
    return _get_session_or_404(session_id)


@app.post("/api/sessions/{session_id}/analyze", response_model=CandidateAnalysis)
async def analyze_session(session_id: str):
    session = _get_session_or_404(session_id)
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
async def generate_plan_question(session_id: str, payload: SingleQuestionPlanRequest):
    session = _get_session_or_404(session_id)
    if payload.assessment_type not in ASSESSMENT_TO_INPUT_TYPE:
        raise HTTPException(status_code=400, detail=f"Unsupported assessment_type: {payload.assessment_type}")
    difficulty = payload.difficulty if payload.difficulty in ("easy", "medium", "hard") else "medium"
    analysis = session.get("analysis") or {}
    skills: List[str] = list(analysis.get("recommended_topics", [])) + list(analysis.get("strengths", []))
    qid = f"q_{max(1, payload.question_index):03d}"
    return await _generate_single_question(
        session=session,
        section=payload.assessment_type,
        qid=qid,
        difficulty=difficulty,
        skills=skills,
        existing_prompts=payload.existing_questions,
        max_attempts=2,
    )


@app.post("/api/sessions/{session_id}/plan/commit", response_model=InterviewPlan)
async def commit_interview_plan(session_id: str, payload: CommitPlanRequest):
    _get_session_or_404(session_id)
    if not payload.questions:
        raise HTTPException(
            status_code=400,
            detail="Interview configuration produced zero questions. Set at least one section count >= 1.",
        )
    for q in payload.questions:
        _validate_generated_question_completeness(q)
    plan = InterviewPlan(
        plan_id=f"plan_{uuid.uuid4().hex[:8]}",
        section_order=payload.config.section_order,
        section_counts={k: int(v) for k, v in payload.config.section_counts.items()},
        questions=payload.questions,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    db.save_interview_plan(session_id, payload.config.model_dump(), plan.model_dump())
    return plan


@app.post("/api/sessions/{session_id}/plan", response_model=InterviewPlan)
async def create_interview_plan(
    session_id: str,
    config: Optional[InterviewPlanConfig] = None,
):
    session = _get_session_or_404(session_id)

    resolved_config = config or InterviewPlanConfig(
        section_order=settings.section_order_list,  # type: ignore[arg-type]
        section_counts=settings.section_counts_dict,  # type: ignore[arg-type]
        difficulty=settings.default_difficulty,  # type: ignore[arg-type]
    )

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
    return plan


@app.get("/api/sessions/{session_id}/current-question")
async def get_current_question(session_id: str):
    session = _get_session_or_404(session_id)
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

    return {
        "session_id": session_id,
        "plan_id": plan.get("plan_id"),
        "section_order": plan.get("section_order", []),
        "total_questions": len(questions),
        "completed_count": len(answered_ids),
        "current_index": next_index,
        "is_interview_complete": next_q is None,
        "current_question": next_q,
        "completed_question_ids": sorted(answered_ids),
        "code_sandbox_enabled": code_sandbox.mode != "disabled",
        "code_sandbox_mode": code_sandbox.mode,
    }


@app.post("/api/sessions/{session_id}/code/run", response_model=CodeExecutionResult)
async def run_coding_tests(session_id: str, payload: CodeRunRequest):
    session = _get_session_or_404(session_id)
    question = _find_plan_question(session, payload.question_id)
    if question.assessment_type != "coding" or question.required_input_type != "code":
        raise HTTPException(
            status_code=400,
            detail=f"Code execution is only allowed for 'coding' questions, not '{question.assessment_type}'.",
        )
    return await code_sandbox.execute_python(payload.code, question)


@app.post("/api/sessions/{session_id}/questions/{question_id}/audio", response_model=TranscriptionResponse)
async def transcribe_question_audio(
    session_id: str,
    question_id: str,
    file: UploadFile = File(...),
):
    session = _get_session_or_404(session_id)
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
    return TranscriptionResponse(**result, speech_metrics=metrics.model_dump())


@app.post("/api/sessions/{session_id}/questions/{question_id}/diagram", response_model=DiagramInterpretation)
async def interpret_question_diagram(
    session_id: str,
    question_id: str,
    file: UploadFile = File(...),
):
    session = _get_session_or_404(session_id)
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
        return DiagramInterpretation(**raw)
    except ValidationError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Vision model returned invalid diagram interpretation schema: {exc.errors()}",
        ) from exc


@app.post("/api/sessions/{session_id}/questions/{question_id}/submit")
async def submit_structured_answer(
    session_id: str,
    question_id: str,
    payload: StructuredAnswerSubmission,
):
    session = _get_session_or_404(session_id)
    question = _find_plan_question(session, question_id)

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

    try:
        if question.assessment_type == "coding":
            if not payload.code or not payload.code.strip():
                raise HTTPException(status_code=400, detail="Code submission cannot be empty.")
            exec_res = await code_sandbox.execute_python(payload.code, question)
            evaluation = await evaluate_coding(
                question=question,
                code=payload.code,
                execution_result=exec_res,
                jd_text=session["jd_text"],
                colab_client=colab_client,
            )
            answer_summary = payload.code
            diagram_summary = None
            answer_payload = {
                "code": payload.code,
                "execution_result": exec_res.model_dump(),
            }

        elif question.assessment_type == "hr_behavioral":
            if not payload.transcript or not payload.transcript.strip():
                raise HTTPException(
                    status_code=400,
                    detail="Voice transcript is required for HR & Behavioral assessment. Please record and transcribe your answer.",
                )
            metrics = payload.speech_metrics or compute_speech_metrics(
                transcript=payload.transcript,
                duration_seconds=payload.audio_duration_seconds,
                segments=[],
            )
            evaluation = await evaluate_hr_voice(
                question=question,
                transcript=payload.transcript.strip(),
                speech_metrics=metrics,
                jd_text=session["jd_text"],
                colab_client=colab_client,
            )
            answer_summary = payload.transcript.strip()
            diagram_summary = None
            answer_payload = {
                "transcript": payload.transcript.strip(),
                "speech_metrics": metrics.model_dump(),
            }

        elif question.assessment_type == "architecture":
            if not payload.diagram_interpretation:
                raise HTTPException(
                    status_code=400,
                    detail="Diagram interpretation is required. Please submit your drawing on the canvas first.",
                )
            evaluation = await evaluate_architecture(
                question=question,
                diagram_interpretation=payload.diagram_interpretation,
                jd_text=session["jd_text"],
                colab_client=colab_client,
            )
            answer_summary = payload.diagram_interpretation.interpretation_summary or "Diagram submitted"
            diagram_summary = payload.diagram_interpretation.interpretation_summary
            answer_payload = {
                "diagram_interpretation": payload.diagram_interpretation.model_dump(),
            }

        elif question.assessment_type == "written_expression":
            if not payload.written_text or not payload.written_text.strip():
                raise HTTPException(status_code=400, detail="Written response cannot be empty.")
            evaluation = await evaluate_written_expression(
                question=question,
                written_text=payload.written_text.strip(),
                jd_text=session["jd_text"],
                colab_client=colab_client,
            )
            answer_summary = payload.written_text.strip()
            diagram_summary = None
            answer_payload = {
                "written_text": payload.written_text.strip(),
            }

        else:
            raise HTTPException(status_code=400, detail=f"Unsupported assessment_type: {question.assessment_type}")

    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"AI evaluation returned invalid structured output: {exc}. No score was fabricated; please retry.",
        ) from exc

    turn = db.add_turn(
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
    )
    return turn


@app.post("/api/sessions/{session_id}/webcam-consent")
async def update_webcam_consent(session_id: str, payload: WebcamConsentRequest):
    _get_session_or_404(session_id)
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
async def save_webcam_observations(session_id: str, payload: WebcamObservationIngest):
    session = _get_session_or_404(session_id)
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
async def delete_webcam_observations(session_id: str):
    _get_session_or_404(session_id)
    db.delete_observations(session_id)
    return {"deleted": True}


@app.post("/api/sessions/{session_id}/structured-report", response_model=StructuredFinalReport)
async def generate_structured_report(session_id: str):
    session = _get_session_or_404(session_id)
    try:
        report = await build_structured_report(session, colab_client)
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to synthesize valid structured report: {exc}",
        ) from exc
    db.update_report(session_id, report.model_dump())
    return report


# --- Existing Legacy Routes (Preserved for Backwards Compatibility) ---


@app.post("/api/sessions/{session_id}/question", response_model=QuestionResponse)
async def next_question(session_id: str):
    session = _get_session_or_404(session_id)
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
async def submit_answer(session_id: str, payload: AnswerSubmitRequest):
    session = _get_session_or_404(session_id)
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
async def transcribe_audio(session_id: str, file: UploadFile = File(...)):
    _get_session_or_404(session_id)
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
    file: UploadFile = File(...),
    context: str = Form(default=""),
):
    _get_session_or_404(session_id)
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
async def analyze_frame(session_id: str, file: UploadFile = File(...)):
    session = _get_session_or_404(session_id)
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
async def generate_report(session_id: str):
    session = _get_session_or_404(session_id)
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
