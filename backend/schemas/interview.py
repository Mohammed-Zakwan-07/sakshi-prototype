from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ColabHealthResponse(BaseModel):
    local_backend: str = "ok"
    colab_configured: bool
    colab_connected: bool
    colab_url: Optional[str] = None
    colab_error: Optional[str] = None
    colab_memory: Optional[Dict[str, Any]] = None


class CandidateAnalysis(BaseModel):
    match_score: int = Field(ge=0, le=100)
    summary: str
    strengths: List[str] = []
    gaps: List[str] = []
    recommended_topics: List[str] = []
    initial_question: str


class QuestionResponse(BaseModel):
    question: str
    topic: str = "General"
    difficulty: str = "medium"


class AnswerSubmitRequest(BaseModel):
    question: str = Field(min_length=1)
    topic: Optional[str] = "General"
    answer_text: str = Field(min_length=1)
    diagram_analysis: Optional[str] = None


class AnswerEvaluation(BaseModel):
    score: int = Field(ge=0, le=10)
    feedback: str
    strengths: List[str] = []
    improvements: List[str] = []
    follow_up_needed: bool = False


class TranscriptionResponse(BaseModel):
    text: str
    language: Optional[str] = "en"
    duration_seconds: Optional[float] = None
    segments: List[Dict[str, Any]] = []


class DiagramAnalysisResponse(BaseModel):
    analysis: str


class FrameAnalysisResponse(BaseModel):
    face_detected: bool
    looking_at_screen: Optional[bool] = None
    engagement_note: str


class FinalReport(BaseModel):
    overall_score: int = Field(ge=0, le=100)
    recommendation: str
    technical_score: int = Field(ge=0, le=100)
    communication_score: int = Field(ge=0, le=100)
    problem_solving_score: int = Field(ge=0, le=100)
    summary: str
    strengths: List[str] = []
    areas_for_improvement: List[str] = []
