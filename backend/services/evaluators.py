from typing import Any, Dict, List, Optional
from schemas.interview import (
    AssessmentEvaluation,
    AssessmentQuestion,
    CodeExecutionResult,
    CriterionScore,
    DiagramInterpretation,
    SpeechMetrics,
)
from services.colab_client import ColabClient

WRITING_RUBRICS: Dict[str, List[Dict[str, Any]]] = {
    "essay": [
        {"name": "Relevance & Thesis", "description": "Clear central argument directly addressing the prompt", "weight": 25.0},
        {"name": "Structure & Coherence", "description": "Logical flow, transitions, and paragraph organization", "weight": 25.0},
        {"name": "Clarity & Argumentation", "description": "Clear reasoning supported by concrete points", "weight": 25.0},
        {"name": "Grammar & Mechanics", "description": "Correct grammar, vocabulary, and tone", "weight": 25.0},
    ],
    "technical_explanation": [
        {"name": "Technical Accuracy", "description": "Conceptually accurate explanation without misleading claims", "weight": 30.0},
        {"name": "Audience Accessibility", "description": "Explains jargon clearly for a nontechnical reader using analogies", "weight": 30.0},
        {"name": "Structure & Clarity", "description": "Step-by-step progression from intuition to detail", "weight": 25.0},
        {"name": "Grammar & Conciseness", "description": "Clean, readable prose", "weight": 15.0},
    ],
    "creative_writing": [
        {"name": "Originality & Creativity", "description": "Imaginative framing, voice, and narrative engagement", "weight": 35.0},
        {"name": "Narrative Structure & Pacing", "description": "Cohesive arc, setting, and resolution", "weight": 25.0},
        {"name": "Clarity & Imagery", "description": "Vivid, purposeful language and coherence", "weight": 25.0},
        {"name": "Grammar & Craft", "description": "Controlled syntax and prose quality", "weight": 15.0},
    ],
    "workplace_problem": [
        {"name": "Problem Framing & Relevance", "description": "Accurately identifies root causes and stakeholders", "weight": 25.0},
        {"name": "Practical Action Plan", "description": "Concrete, feasible steps and trade-off awareness", "weight": 35.0},
        {"name": "Structure & Clarity", "description": "Clear, organized communication", "weight": 20.0},
        {"name": "Professional Tone & Grammar", "description": "Constructive, professional writing quality", "weight": 20.0},
    ],
    "customer_response": [
        {"name": "Empathy & Tone", "description": "Respectful, calm, customer-focused professionalism", "weight": 30.0},
        {"name": "Resolution & Ownership", "description": "Clear next steps, accountability, and accuracy", "weight": 30.0},
        {"name": "Clarity & Structure", "description": "Easy-to-follow response without ambiguity", "weight": 20.0},
        {"name": "Grammar & Polish", "description": "Error-free business communication", "weight": 20.0},
    ],
}


def _clamp_score(val: Any) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric criterion score from model: {val!r}") from exc
    return round(max(0.0, min(100.0, num)), 1)


def _weighted_total(criteria: List[CriterionScore]) -> Optional[int]:
    scored = [c for c in criteria if c.score is not None]
    if not scored or len(scored) != len(criteria):
        return None
    total_weight = sum(c.weight for c in scored)
    if total_weight <= 0:
        return None
    weighted = sum((c.score or 0.0) * c.weight for c in scored) / total_weight
    return int(round(max(0.0, min(100.0, weighted))))


def _validate_llm_criteria(
    raw: Dict[str, Any], expected_criteria: List[Dict[str, Any]]
) -> List[CriterionScore]:
    raw_list = raw.get("criterion_scores")
    if not isinstance(raw_list, list) or not raw_list:
        raise ValueError("Model output missing non-empty 'criterion_scores' list.")

    by_name = {
        str(item.get("criterion", "")).strip().lower(): item
        for item in raw_list
        if isinstance(item, dict)
    }
    validated: List[CriterionScore] = []
    for idx, exp in enumerate(expected_criteria):
        exp_name = exp["name"]
        matched = by_name.get(exp_name.lower())
        if matched is None and idx < len(raw_list) and isinstance(raw_list[idx], dict):
            matched = raw_list[idx]
        if matched is None:
            raise ValueError(f"Model output missing criterion score for '{exp_name}'.")
        validated.append(
            CriterionScore(
                criterion=exp_name,
                score=_clamp_score(matched.get("score")),
                max_score=100.0,
                weight=float(exp.get("weight", 1.0)),
                evidence=str(matched.get("evidence", "")).strip(),
                notes=str(matched.get("notes", "")).strip(),
            )
        )
    return validated


async def evaluate_coding(
    question: AssessmentQuestion,
    code: str,
    execution_result: CodeExecutionResult,
    jd_text: str,
    colab_client: ColabClient,
) -> AssessmentEvaluation:
    """Evaluate coding solution using deterministic test results as primary evidence and Qwen for quality review."""
    llm_criteria_spec = [
        {"name": "Algorithmic Efficiency", "weight": 20.0},
        {"name": "Edge-Case Handling", "weight": 15.0},
        {"name": "Code Readability", "weight": 15.0},
    ]

    llm_raw = await colab_client.evaluate_coding_solution(
        question=question.question,
        code=code,
        execution_summary=execution_result.model_dump(),
        jd_text=jd_text,
        criteria=[c["name"] for c in llm_criteria_spec],
    )
    llm_criteria = _validate_llm_criteria(llm_raw, llm_criteria_spec)

    uncertainty_notes: List[str] = []
    if execution_result.execution_enabled and execution_result.total_count > 0:
        correctness_score = round(
            (execution_result.passed_count / execution_result.total_count) * 100.0, 1
        )
        correctness_criterion = CriterionScore(
            criterion="Functional Correctness",
            score=correctness_score,
            max_score=100.0,
            weight=50.0,
            evidence=f"Passed {execution_result.passed_count}/{execution_result.total_count} deterministic test cases in isolated sandbox ({execution_result.sandbox_mode}).",
            notes=execution_result.error_message or "",
        )
        all_criteria = [correctness_criterion, *llm_criteria]
        total_score = _weighted_total(all_criteria)
        eval_status = "completed"
        method = f"Isolated Sandbox ({execution_result.sandbox_mode}) + Qwen2.5-3B-Instruct"
    else:
        correctness_criterion = CriterionScore(
            criterion="Functional Correctness",
            score=None,
            max_score=100.0,
            weight=50.0,
            evidence="Not executed — isolated code execution sandbox is unavailable.",
            notes=execution_result.error_message or "Configure CODE_SANDBOX_MODE and CODE_SANDBOX_URL to run deterministic test cases.",
        )
        all_criteria = [correctness_criterion, *llm_criteria]
        total_score = None
        eval_status = "partial_static_review"
        method = "Static Review Only (Qwen2.5-3B-Instruct; Sandbox Disabled)"
        uncertainty_notes.append(
            "Deterministic test-case execution did not run because no isolated code sandbox is configured; total score is withheld rather than fabricated."
        )

    return AssessmentEvaluation(
        assessment_type="coding",
        question_id=question.question_id,
        criterion_scores=all_criteria,
        supporting_evidence={
            "execution_enabled": execution_result.execution_enabled,
            "execution_status": execution_result.execution_status,
            "passed_count": execution_result.passed_count,
            "total_count": execution_result.total_count,
            "test_results": [t.model_dump() for t in execution_result.test_results],
            "code_line_count": len(code.splitlines()),
        },
        total_score=total_score,
        max_score=100,
        feedback=str(llm_raw.get("feedback", "")).strip() or "Coding submission reviewed.",
        strengths=[str(s) for s in llm_raw.get("strengths", [])],
        improvements=[str(i) for i in llm_raw.get("improvements", [])],
        evaluation_status=eval_status,
        evaluation_method=method,
        uncertainty_notes=uncertainty_notes,
    )


async def evaluate_hr_voice(
    question: AssessmentQuestion,
    transcript: str,
    speech_metrics: SpeechMetrics,
    jd_text: str,
    colab_client: ColabClient,
) -> AssessmentEvaluation:
    """Evaluate HR & Behavioral spoken response content and measurable speech characteristics."""
    criteria_spec = [
        {"name": "Relevance to Question", "weight": 25.0},
        {"name": "Clarity & Structure", "weight": 25.0},
        {"name": "Completeness", "weight": 20.0},
        {"name": "Use of Examples", "weight": 15.0},
        {"name": "Communication Effectiveness", "weight": 15.0},
    ]

    llm_raw = await colab_client.evaluate_hr_response(
        question=question.question,
        transcript=transcript,
        speech_metrics=speech_metrics.model_dump(),
        jd_text=jd_text,
        rubric=[c["name"] for c in criteria_spec],
    )
    criteria = _validate_llm_criteria(llm_raw, criteria_spec)
    total_score = _weighted_total(criteria)

    uncertainty_notes = [
        speech_metrics.pronunciation_note,
    ]
    if speech_metrics.asr_confidence_label == "low":
        uncertainty_notes.append(
            "Whisper ASR reported low transcription confidence on some segments; verify transcript accuracy."
        )

    return AssessmentEvaluation(
        assessment_type="hr_behavioral",
        question_id=question.question_id,
        criterion_scores=criteria,
        supporting_evidence={
            "transcript_word_count": speech_metrics.word_count,
            "speech_metrics": speech_metrics.model_dump(),
        },
        total_score=total_score,
        max_score=100,
        feedback=str(llm_raw.get("feedback", "")).strip() or "Behavioral response evaluated.",
        strengths=[str(s) for s in llm_raw.get("strengths", [])],
        improvements=[str(i) for i in llm_raw.get("improvements", [])],
        evaluation_status="completed",
        evaluation_method="Faster-Whisper + Speech Telemetry + Qwen2.5-3B-Instruct",
        uncertainty_notes=uncertainty_notes,
    )


async def evaluate_architecture(
    question: AssessmentQuestion,
    diagram_interpretation: DiagramInterpretation,
    jd_text: str,
    colab_client: ColabClient,
) -> AssessmentEvaluation:
    """Evaluate system/compiler architecture diagram against question-specific expected components & relationships."""
    if (
        diagram_interpretation.confidence in ("low", "uncertain")
        or not diagram_interpretation.components_detected
    ):
        reason = (
            diagram_interpretation.uncertainty_reason
            or "Vision model could not confidently identify architectural components or structure from the submitted diagram."
        )
        return AssessmentEvaluation(
            assessment_type="architecture",
            question_id=question.question_id,
            criterion_scores=[],
            supporting_evidence={
                "diagram_interpretation": diagram_interpretation.model_dump(),
                "expected_components": question.expected_components,
                "expected_relationships": question.expected_relationships,
            },
            total_score=None,
            max_score=100,
            feedback=(
                f"Diagram evaluation marked uncertain: {reason} "
                "Please add clearer component labels and directional arrows and resubmit."
            ),
            strengths=[],
            improvements=["Label major components clearly and connect them with directional arrows."],
            evaluation_status="uncertain",
            evaluation_method="Qwen2.5-VL-3B-Instruct (Uncertainty Returned)",
            uncertainty_notes=[reason],
        )

    criteria_spec = [
        {"name": "Required Components", "weight": 25.0},
        {"name": "Component Naming Accuracy", "weight": 15.0},
        {"name": "Component Relationships", "weight": 20.0},
        {"name": "Data Flow Direction", "weight": 20.0},
        {"name": "Architectural Correctness", "weight": 20.0},
    ]

    llm_raw = await colab_client.evaluate_architecture_diagram(
        question=question.question,
        diagram_interpretation=diagram_interpretation.model_dump(),
        expected_components=question.expected_components,
        expected_relationships=question.expected_relationships,
        jd_text=jd_text,
        criteria=[c["name"] for c in criteria_spec],
    )
    criteria = _validate_llm_criteria(llm_raw, criteria_spec)
    total_score = _weighted_total(criteria)

    uncertainty_notes: List[str] = []
    if diagram_interpretation.confidence == "medium":
        uncertainty_notes.append(
            "Vision model reported medium confidence interpreting some labels or connectors in the diagram."
        )

    return AssessmentEvaluation(
        assessment_type="architecture",
        question_id=question.question_id,
        criterion_scores=criteria,
        supporting_evidence={
            "diagram_interpretation": diagram_interpretation.model_dump(),
            "expected_components": question.expected_components,
            "expected_relationships": question.expected_relationships,
        },
        total_score=total_score,
        max_score=100,
        feedback=str(llm_raw.get("feedback", "")).strip() or "Architecture diagram evaluated.",
        strengths=[str(s) for s in llm_raw.get("strengths", [])],
        improvements=[str(i) for i in llm_raw.get("improvements", [])],
        evaluation_status="completed",
        evaluation_method="Qwen2.5-VL-3B-Instruct + Qwen2.5-3B-Instruct Rubric",
        uncertainty_notes=uncertainty_notes,
    )


async def evaluate_written_expression(
    question: AssessmentQuestion,
    written_text: str,
    jd_text: str,
    colab_client: ColabClient,
) -> AssessmentEvaluation:
    """Evaluate written expression using task-specific writing rubrics (essay, technical explanation, creative, etc.)."""
    subtype = question.writing_subtype or "essay"
    criteria_spec = WRITING_RUBRICS.get(subtype, WRITING_RUBRICS["essay"])

    words = [w for w in written_text.split() if w.strip()]
    word_count = len(words)
    char_count = len(written_text)

    word_limit_note = ""
    if question.word_limit:
        if word_count < question.word_limit.min_words:
            word_limit_note = (
                f"Response is below the suggested minimum word count ({word_count} vs {question.word_limit.min_words} words)."
            )
        elif word_count > question.word_limit.max_words:
            word_limit_note = (
                f"Response exceeds the suggested maximum word count ({word_count} vs {question.word_limit.max_words} words)."
            )

    llm_raw = await colab_client.evaluate_written_response(
        question=question.question,
        written_text=written_text,
        writing_subtype=subtype,
        rubric=criteria_spec,
        word_count=word_count,
        word_limit=question.word_limit.model_dump() if question.word_limit else None,
        jd_text=jd_text,
    )
    criteria = _validate_llm_criteria(llm_raw, criteria_spec)
    total_score = _weighted_total(criteria)

    uncertainty_notes = [word_limit_note] if word_limit_note else []

    return AssessmentEvaluation(
        assessment_type="written_expression",
        question_id=question.question_id,
        criterion_scores=criteria,
        supporting_evidence={
            "writing_subtype": subtype,
            "word_count": word_count,
            "character_count": char_count,
            "word_limit": question.word_limit.model_dump() if question.word_limit else None,
        },
        total_score=total_score,
        max_score=100,
        feedback=str(llm_raw.get("feedback", "")).strip() or "Written expression evaluated.",
        strengths=[str(s) for s in llm_raw.get("strengths", [])],
        improvements=[str(i) for i in llm_raw.get("improvements", [])],
        evaluation_status="completed",
        evaluation_method=f"Qwen2.5-3B-Instruct ({subtype} rubric)",
        uncertainty_notes=uncertainty_notes,
    )
