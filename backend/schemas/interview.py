import json
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

AssessmentType = Literal["coding", "hr_behavioral", "architecture", "written_expression"]
InputType = Literal["code", "voice", "diagram", "text"]
WritingSubtype = Literal[
    "essay",
    "technical_explanation",
    "creative_writing",
    "workplace_problem",
    "customer_response",
]
GazeCategory = Literal["center", "left", "right", "up", "down", "unknown"]

ASSESSMENT_TO_INPUT_TYPE: Dict[str, str] = {
    "coding": "code",
    "hr_behavioral": "voice",
    "architecture": "diagram",
    "written_expression": "text",
}

ASSESSMENT_TITLES: Dict[str, str] = {
    "coding": "Coding Assessment",
    "hr_behavioral": "HR & Behavioral Assessment",
    "architecture": "System & Compiler Architecture",
    "written_expression": "Creative & Written Expression",
}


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
    initial_question: str = ""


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
    speech_metrics: Optional[Dict[str, Any]] = None


class DiagramAnalysisResponse(BaseModel):
    analysis: str
    interpretation: Optional[Dict[str, Any]] = None


class FrameAnalysisResponse(BaseModel):
    face_detected: bool
    looking_at_screen: Optional[bool] = None
    engagement_note: str
    head_orientation: Optional[str] = None
    gaze_category: Optional[str] = None
    yaw_deg: Optional[float] = None
    pitch_deg: Optional[float] = None


class FinalReport(BaseModel):
    overall_score: int = Field(ge=0, le=100)
    recommendation: str
    technical_score: int = Field(ge=0, le=100)
    communication_score: int = Field(ge=0, le=100)
    problem_solving_score: int = Field(ge=0, le=100)
    summary: str
    strengths: List[str] = []
    areas_for_improvement: List[str] = []


# --- Structured Multimodal Assessment Schemas ---


class CodingTestCase(BaseModel):
    input: str = ""
    expected_output: str = ""
    description: str = ""
    is_hidden: bool = False

    @field_validator("input", "expected_output", mode="before")
    @classmethod
    def coerce_json_value_to_str(cls, v: Any) -> str:
        if v is None:
            return ""
        if isinstance(v, str):
            return v
        return json.dumps(v)


def normalize_percentage_rubric_weights(rubric: List["RubricCriterion"]) -> List["RubricCriterion"]:
    """Validate 0-100 percentage weights; convert only unambiguous 0-1 fractions or minor rounding drift."""
    if not rubric:
        return rubric
    weights = [float(item.weight) for item in rubric]
    if any(w <= 0 for w in weights):
        raise ValueError("All rubric criterion weights must be > 0.")

    total = sum(weights)
    # Unambiguous 0.0-1.0 fractional convention (e.g., [0.4, 0.3, 0.3])
    if all(w <= 1.0 for w in weights) and 0.99 <= total <= 1.01:
        scaled = [round(w * 100.0, 2) for w in weights]
        diff = round(100.0 - sum(scaled), 2)
        if diff != 0:
            scaled[-1] = round(scaled[-1] + diff, 2)
        return [item.model_copy(update={"weight": s}) for item, s in zip(rubric, scaled)]

    # Standard 0-100 percentage convention (allow minor rounding drift 99.0-101.0)
    if any(w > 100.0 for w in weights):
        raise ValueError("Rubric criterion weights must be <= 100 on the 0-100 percentage scale.")
    if not (99.0 <= total <= 101.0):
        raise ValueError(
            f"Rubric percentage weights must sum to 100 (got {round(total, 2)})."
        )
    if abs(total - 100.0) > 1e-6:
        scaled = [round((w / total) * 100.0, 2) for w in weights]
        diff = round(100.0 - sum(scaled), 2)
        if diff != 0:
            scaled[-1] = round(scaled[-1] + diff, 2)
        return [item.model_copy(update={"weight": s}) for item, s in zip(rubric, scaled)]

    return rubric


class RubricCriterion(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""
    weight: float = Field(gt=0, le=100)


class WordLimit(BaseModel):
    min_words: int = Field(default=50, ge=0)
    max_words: int = Field(default=500, ge=10)

    @model_validator(mode="after")
    def validate_bounds(self) -> "WordLimit":
        if self.min_words > self.max_words:
            raise ValueError(
                f"word_limit.min_words ({self.min_words}) must be <= max_words ({self.max_words})"
            )
        return self


class AssessmentQuestion(BaseModel):
    question_id: str
    assessment_type: AssessmentType
    required_input_type: InputType
    question: str = Field(min_length=5)
    topic: str = "General"
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    time_limit_seconds: int = Field(default=900, ge=60, le=7200)
    rubric: List[RubricCriterion] = []
    # Coding-specific metadata
    test_cases: List[CodingTestCase] = []
    starter_code: Optional[str] = None
    function_name: Optional[str] = None
    # Architecture-specific metadata
    expected_components: List[str] = []
    expected_relationships: List[str] = []
    # Writing-specific metadata
    writing_subtype: Optional[WritingSubtype] = None
    word_limit: Optional[WordLimit] = None

    @model_validator(mode="after")
    def validate_input_and_rubric(self) -> "AssessmentQuestion":
        expected = ASSESSMENT_TO_INPUT_TYPE[self.assessment_type]
        if self.required_input_type != expected:
            raise ValueError(
                f"assessment_type '{self.assessment_type}' requires required_input_type='{expected}', got '{self.required_input_type}'"
            )
        if self.rubric:
            self.rubric = normalize_percentage_rubric_weights(self.rubric)
        return self


class InterviewPlanConfig(BaseModel):
    section_order: List[AssessmentType] = [
        "coding",
        "hr_behavioral",
        "architecture",
        "written_expression",
    ]
    section_counts: Dict[AssessmentType, int] = {
        "coding": 1,
        "hr_behavioral": 1,
        "architecture": 1,
        "written_expression": 1,
    }
    difficulty: Literal["easy", "medium", "hard"] = "medium"


class InterviewPlan(BaseModel):
    plan_id: str
    section_order: List[AssessmentType]
    section_counts: Dict[str, int]
    questions: List[AssessmentQuestion]
    created_at: str


class CodeRunRequest(BaseModel):
    question_id: str
    code: str = Field(min_length=1)
    language: Literal["python"] = "python"


class TestCaseResult(BaseModel):
    test_index: int
    description: str = ""
    passed: bool
    expected: str = ""
    actual: str = ""
    error: Optional[str] = None
    runtime_ms: Optional[float] = None


class CodeExecutionResult(BaseModel):
    execution_enabled: bool
    execution_status: Literal[
        "passed",
        "failed",
        "executed",
        "error",
        "timeout",
        "sandbox_unavailable",
    ]
    sandbox_mode: str
    passed_count: int = 0
    total_count: int = 0
    test_results: List[TestCaseResult] = []
    stdout: str = ""
    stderr: str = ""
    error_message: Optional[str] = None


class SpeechMetrics(BaseModel):
    duration_seconds: float = 0.0
    word_count: int = 0
    speaking_rate_wpm: Optional[float] = None
    pause_count: int = 0
    total_pause_seconds: float = 0.0
    avg_pause_seconds: Optional[float] = None
    filler_word_count: int = 0
    speech_to_audio_ratio: Optional[float] = None
    asr_avg_logprob: Optional[float] = None
    asr_confidence_label: str = "unavailable"
    pronunciation_status: str = "unavailable"
    pronunciation_note: str = (
        "Pronunciation scoring is unavailable: ASR transcription confidence does not measure "
        "phoneme-level pronunciation, and regional or non-native accents are not penalized."
    )


class DiagramInterpretation(BaseModel):
    is_meaningful_diagram: Optional[bool] = None
    visual_evidence: str = ""
    components_detected: List[str] = []
    relationships_detected: List[str] = []
    data_flow_direction: str = ""
    confidence: Literal["high", "medium", "low", "uncertain"] = "medium"
    uncertainty_reason: Optional[str] = None
    interpretation_summary: str = ""


class CriterionScore(BaseModel):
    criterion: str
    score: Optional[float] = Field(default=None, ge=0, le=100)
    max_score: float = 100.0
    weight: float = 1.0
    evidence: str = ""
    notes: str = ""


class AssessmentEvaluation(BaseModel):
    assessment_type: AssessmentType
    question_id: str
    criterion_scores: List[CriterionScore] = []
    supporting_evidence: Dict[str, Any] = {}
    total_score: Optional[int] = Field(default=None, ge=0, le=100)
    max_score: int = 100
    feedback: str
    strengths: List[str] = []
    improvements: List[str] = []
    evaluation_status: Literal[
        "completed",
        "partial_static_review",
        "uncertain",
        "incomplete",
        "skipped",
        "failed",
    ] = "completed"
    evaluation_method: str
    uncertainty_notes: List[str] = []


class StructuredAnswerSubmission(BaseModel):
    question_id: str
    assessment_type: AssessmentType
    input_type: InputType
    code: Optional[str] = None
    transcript: Optional[str] = None
    speech_metrics: Optional[SpeechMetrics] = None
    audio_duration_seconds: Optional[float] = None
    diagram_interpretation: Optional[DiagramInterpretation] = None
    diagram_submitted: bool = False
    written_text: Optional[str] = None
    webcam_active: Optional[bool] = None


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1)
    password: str = Field(min_length=1)


class CandidateProfileInfo(BaseModel):
    candidate_id: str
    email: str
    candidate_name: str
    job_title: str


class AuthResponse(BaseModel):
    token: str
    candidate: CandidateProfileInfo


class CandidateDashboardResponse(BaseModel):
    candidate: CandidateProfileInfo
    session_id: Optional[str] = None
    interview_status: Literal["Not Started", "In Progress", "Completed"]
    completed_count: int = 0
    total_questions: int = 0
    instructions: List[str] = []


class DraftSaveRequest(BaseModel):
    code: Optional[str] = None
    written_text: Optional[str] = None
    transcript: Optional[str] = None
    audio_duration_seconds: Optional[float] = None


class TimeoutSubmissionRequest(BaseModel):
    code: Optional[str] = None
    written_text: Optional[str] = None
    transcript: Optional[str] = None
    audio_duration_seconds: Optional[float] = None
    diagram_submitted: bool = False


class MonitoringEvent(BaseModel):
    event_id: Optional[str] = None
    event_type: Literal["tab_hidden", "window_blur", "returned", "page_hide"]
    timestamp_iso: str
    duration_away_seconds: Optional[float] = None
    question_id: Optional[str] = None


class MonitoringIngestRequest(BaseModel):
    events: List[MonitoringEvent] = []


class MonitoringSummary(BaseModel):
    total_departures: int = 0
    total_away_seconds: float = 0.0
    events: List[MonitoringEvent] = []
    updated_at: Optional[str] = None


class WebcamConsentRequest(BaseModel):
    consent_given: bool
    reason: Optional[str] = None


class WebcamObservationEvent(BaseModel):
    timestamp_iso: str
    face_detected: bool
    head_orientation: str = "unknown"
    gaze_category: GazeCategory = "unknown"


class WebcamObservationIngest(BaseModel):
    question_id: Optional[str] = None
    events: List[WebcamObservationEvent] = []


class WebcamObservationSummary(BaseModel):
    consent_given: bool = False
    total_samples: int = 0
    face_detected_ratio: Optional[float] = None
    head_turns_count: int = 0
    gaze_distribution: Dict[str, int] = {}
    neutral_observations: List[str] = []
    events: List[WebcamObservationEvent] = []
    updated_at: Optional[str] = None


class CategoryReportSection(BaseModel):
    assessment_type: AssessmentType
    title: str
    status: Literal["completed", "partial", "uncertain", "incomplete", "skipped"]
    score: Optional[int] = Field(default=None, ge=0, le=100)
    max_score: int = 100
    questions_answered: int = 0
    questions_planned: int = 0
    criterion_breakdown: List[CriterionScore] = []
    strengths: List[str] = []
    areas_for_improvement: List[str] = []
    feedback: str = ""
    evidence_notes: List[str] = []


class StructuredFinalReport(BaseModel):
    candidate_name: str = ""
    job_title: str = ""
    overall_score: Optional[int] = Field(default=None, ge=0, le=100)
    decision_support_status: str = "Human Review Required — Decision Support Only"
    is_complete: bool = False
    categories: List[CategoryReportSection] = []
    technical_feedback: str = ""
    communication_feedback: str = ""
    missing_skills: List[str] = []
    strengths: List[str] = []
    areas_for_improvement: List[str] = []
    summary: str = ""
    resume_job_suitability: Optional[Dict[str, Any]] = None
    question_timings: List[Dict[str, Any]] = []
    late_or_timed_out_count: int = 0
    skipped_count: int = 0
    skipped_questions: List[Dict[str, Any]] = []
    monitoring_summary: Optional[Dict[str, Any]] = None
    evidence_and_uncertainty_notes: List[str] = []
    webcam_observations_excluded_from_scoring: bool = True
    webcam_observations: Optional[WebcamObservationSummary] = None
