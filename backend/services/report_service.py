from typing import Any, Dict, List, Optional
from schemas.interview import (
    ASSESSMENT_TITLES,
    AssessmentType,
    CategoryReportSection,
    CriterionScore,
    StructuredFinalReport,
    WebcamObservationSummary,
)
from services.colab_client import ColabClient


async def build_structured_report(
    session: Dict[str, Any],
    colab_client: ColabClient,
) -> StructuredFinalReport:
    """Build a structured category-separated final report without fabricating missing scores or using webcam data."""
    plan = session.get("interview_plan") or {}
    section_order: List[AssessmentType] = plan.get(
        "section_order",
        ["coding", "hr_behavioral", "architecture", "written_expression"],
    )
    planned_questions: List[Dict[str, Any]] = plan.get("questions", [])
    turns: List[Dict[str, Any]] = session.get("turns", [])

    categories: List[CategoryReportSection] = []
    scored_category_totals: List[int] = []
    evidence_notes: List[str] = []
    all_completed = True

    skipped_questions: List[Dict[str, Any]] = []
    for cat in section_order:
        cat_planned = [q for q in planned_questions if q.get("assessment_type") == cat]
        cat_turns = [t for t in turns if t.get("assessment_type") == cat]

        # Backwards compatibility for legacy untyped turns
        if not cat_turns and not planned_questions and cat == "written_expression":
            cat_turns = [t for t in turns if not t.get("assessment_type")]

        planned_count = len(cat_planned)
        answered_count = len(cat_turns)

        turn_scores: List[int] = []
        criteria_acc: List[CriterionScore] = []
        cat_strengths: List[str] = []
        cat_improvements: List[str] = []
        cat_feedback_parts: List[str] = []
        cat_notes: List[str] = []
        has_uncertain = False
        has_partial = False
        has_skipped = False

        for t in cat_turns:
            ev = t.get("evaluation") or {}
            t_status = ev.get("evaluation_status") or t.get("evaluation_status")
            if t_status == "skipped":
                has_skipped = True
                skipped_questions.append(
                    {
                        "question_id": t.get("question_id"),
                        "assessment_type": cat,
                        "title": ASSESSMENT_TITLES[cat],
                        "question": t.get("question"),
                    }
                )
            elif t_status == "uncertain":
                has_uncertain = True
            elif t_status in ("partial_static_review", "incomplete"):
                has_partial = True

            if ev.get("total_score") is not None:
                turn_scores.append(int(ev["total_score"]))
            elif ev.get("score") is not None and "total_score" not in ev:
                # Legacy 0-10 score conversion only for pre-redesign legacy turns
                turn_scores.append(int(ev["score"]) * 10)

            for c in ev.get("criterion_scores", []):
                criteria_acc.append(CriterionScore(**c))
            cat_strengths.extend(ev.get("strengths", []))
            cat_improvements.extend(ev.get("improvements", []))
            if ev.get("feedback"):
                cat_feedback_parts.append(ev["feedback"])
            for note in ev.get("uncertainty_notes", []):
                cat_notes.append(note)
                evidence_notes.append(f"[{ASSESSMENT_TITLES[cat]}] {note}")

        if answered_count == 0 or (planned_count > 0 and answered_count < planned_count):
            all_completed = False
            cat_status = "incomplete"
            cat_score: Optional[int] = None
            if answered_count == 0:
                cat_notes.append("No responses submitted for this assessment category.")
        elif has_skipped and not turn_scores:
            all_completed = False
            cat_status = "skipped"
            cat_score = None
        elif has_uncertain and not turn_scores:
            all_completed = False
            cat_status = "uncertain"
            cat_score = None
        elif has_partial or len(turn_scores) != answered_count:
            all_completed = False
            cat_status = "partial"
            cat_score = None
        else:
            cat_status = "completed"
            cat_score = int(round(sum(turn_scores) / len(turn_scores)))
            scored_category_totals.append(cat_score)

        categories.append(
            CategoryReportSection(
                assessment_type=cat,
                title=ASSESSMENT_TITLES[cat],
                status=cat_status,
                score=cat_score,
                max_score=100,
                questions_answered=answered_count,
                questions_planned=planned_count,
                criterion_breakdown=criteria_acc,
                strengths=list(dict.fromkeys(cat_strengths))[:6],
                areas_for_improvement=list(dict.fromkeys(cat_improvements))[:6],
                feedback=" ".join(cat_feedback_parts).strip(),
                evidence_notes=list(dict.fromkeys(cat_notes)),
            )
        )

    overall_score: Optional[int] = None
    if all_completed and scored_category_totals:
        overall_score = int(round(sum(scored_category_totals) / len(scored_category_totals)))
    elif not all_completed:
        evidence_notes.append(
            "Overall composite score is withheld because one or more assessment categories are incomplete, uncertain, or awaiting sandboxed execution."
        )

    qa_evidence = [
        {
            "assessment_type": t.get("assessment_type"),
            "question": t.get("question"),
            "answer_excerpt": (t.get("answer") or "")[:400],
            "total_score": (t.get("evaluation") or {}).get("total_score"),
            "evaluation_status": (t.get("evaluation") or {}).get("evaluation_status"),
            "feedback": (t.get("evaluation") or {}).get("feedback"),
        }
        for t in turns
    ]

    synthesis = await colab_client.synthesize_structured_report(
        jd_text=session["jd_text"],
        resume_text=session["resume_text"],
        category_summaries=[c.model_dump() for c in categories],
        qa_evidence=qa_evidence,
    )

    obs_raw = session.get("observations")
    obs_summary = WebcamObservationSummary(**obs_raw) if obs_raw else None

    timings_map = session.get("question_timings") or {}
    question_timings: List[Dict[str, Any]] = []
    late_or_timed_out_count = 0
    for q in planned_questions:
        qid = q.get("question_id")
        t_rec = timings_map.get(qid) or {}
        t_status = t_rec.get("timing_status") or "not_recorded"
        if t_status in ("late", "timed_out"):
            late_or_timed_out_count += 1
        question_timings.append(
            {
                "question_id": qid,
                "assessment_type": q.get("assessment_type"),
                "title": ASSESSMENT_TITLES.get(q.get("assessment_type", ""), q.get("assessment_type", "")),
                "time_limit_seconds": q.get("time_limit_seconds"),
                "started_at": t_rec.get("started_at"),
                "submitted_at": t_rec.get("submitted_at"),
                "elapsed_seconds": t_rec.get("elapsed_seconds"),
                "timing_status": t_status,
            }
        )

    analysis_raw = session.get("analysis")
    resume_job_suitability = None
    if isinstance(analysis_raw, dict) and analysis_raw:
        resume_job_suitability = {
            "match_score": analysis_raw.get("match_score"),
            "summary": analysis_raw.get("summary"),
            "strengths": analysis_raw.get("strengths", []),
            "gaps": analysis_raw.get("gaps", []),
        }

    return StructuredFinalReport(
        candidate_name=session.get("candidate_name") or "",
        job_title=session.get("job_title") or "",
        overall_score=overall_score,
        decision_support_status="Human Review Required — Decision Support Only",
        is_complete=all_completed,
        categories=categories,
        technical_feedback=str(synthesis.get("technical_feedback", "")).strip(),
        communication_feedback=str(synthesis.get("communication_feedback", "")).strip(),
        missing_skills=[str(s) for s in synthesis.get("missing_skills", [])],
        strengths=[str(s) for s in synthesis.get("strengths", [])],
        areas_for_improvement=[str(a) for a in synthesis.get("areas_for_improvement", [])],
        summary=str(synthesis.get("summary", "")).strip(),
        resume_job_suitability=resume_job_suitability,
        question_timings=question_timings,
        late_or_timed_out_count=late_or_timed_out_count,
        skipped_count=len(skipped_questions),
        skipped_questions=skipped_questions,
        monitoring_summary=session.get("monitoring_summary"),
        evidence_and_uncertainty_notes=list(dict.fromkeys(evidence_notes)),
        webcam_observations_excluded_from_scoring=True,
        webcam_observations=obs_summary,
    )
