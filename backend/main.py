import uuid
from typing import Optional
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import get_settings
from database import Database
from schemas.interview import (
    AnswerEvaluation,
    AnswerSubmitRequest,
    CandidateAnalysis,
    ColabHealthResponse,
    DiagramAnalysisResponse,
    FinalReport,
    FrameAnalysisResponse,
    QuestionResponse,
    TranscriptionResponse,
)
from services.colab_client import ColabClient, ColabConnectionError
from services.pdf_service import extract_text_from_pdf

settings = get_settings()
db = Database(settings.database_path)
colab_client = ColabClient(
    base_url=settings.colab_base_url,
    api_key=settings.colab_api_key,
    timeout_seconds=settings.request_timeout_seconds,
)

app = FastAPI(
    title="AI Interview Platform — Local Backend",
    version="1.0.0",
    description="Local orchestration API (FastAPI + SQLite + PyMuPDF) forwarding AI inference to Google Colab.",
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


@app.get("/api/health", response_model=ColabHealthResponse)
async def health_check():
    colab_status = await colab_client.check_health()
    return ColabHealthResponse(local_backend="ok", **colab_status)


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
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")
    return session


@app.post("/api/sessions/{session_id}/analyze", response_model=CandidateAnalysis)
async def analyze_session(session_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")

    result = await colab_client.analyze_candidate(session["jd_text"], session["resume_text"])
    validated = CandidateAnalysis(**result)
    db.update_analysis(session_id, validated.model_dump())
    return validated


@app.post("/api/sessions/{session_id}/question", response_model=QuestionResponse)
async def next_question(session_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")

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
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")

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
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    result = await colab_client.transcribe_audio(
        filename=file.filename or "recording.webm",
        content=audio_bytes,
        content_type=file.content_type or "audio/webm",
    )
    return TranscriptionResponse(**result)


@app.post("/api/sessions/{session_id}/diagram", response_model=DiagramAnalysisResponse)
async def analyze_diagram(
    session_id: str,
    file: UploadFile = File(...),
    context: str = Form(default=""),
):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")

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
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")

    frame_bytes = await file.read()
    if not frame_bytes:
        raise HTTPException(status_code=400, detail="Uploaded frame is empty.")

    result = await colab_client.analyze_frame(
        filename=file.filename or "frame.jpg",
        content=frame_bytes,
        content_type=file.content_type or "image/jpeg",
    )
    validated = FrameAnalysisResponse(**result)
    db.append_frame_note(session_id, validated.engagement_note)
    return validated


@app.post("/api/sessions/{session_id}/report", response_model=FinalReport)
async def generate_report(session_id: str):
    session = db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found.")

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
