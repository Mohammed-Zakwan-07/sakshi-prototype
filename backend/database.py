import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Lightweight SQLite persistence with non-destructive migrations for structured assessments."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _ensure_columns(
        self, conn: sqlite3.Connection, table: str, columns: Dict[str, str]
    ) -> None:
        existing = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for col_name, col_def in columns.items():
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS candidates (
                    candidate_id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    candidate_name TEXT NOT NULL,
                    job_title TEXT NOT NULL,
                    jd_text TEXT NOT NULL,
                    resume_text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS auth_tokens (
                    token TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (candidate_id) REFERENCES candidates(candidate_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS sessions (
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

                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    topic TEXT,
                    answer TEXT NOT NULL,
                    diagram_analysis TEXT,
                    evaluation_json TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );
                """
            )
            self._ensure_columns(
                conn,
                "sessions",
                {
                    "candidate_id": "TEXT",
                    "job_title": "TEXT",
                    "config_json": "TEXT",
                    "interview_plan_json": "TEXT",
                    "webcam_consent_json": "TEXT",
                    "observations_json": "TEXT",
                    "question_timings_json": "TEXT DEFAULT '{}'",
                    "monitoring_events_json": "TEXT DEFAULT '[]'",
                    "monitoring_summary_json": "TEXT",
                    "drafts_json": "TEXT DEFAULT '{}'",
                    "updated_at": "TEXT",
                },
            )
            self._ensure_columns(
                conn,
                "turns",
                {
                    "question_id": "TEXT",
                    "assessment_type": "TEXT",
                    "required_input_type": "TEXT",
                    "question_metadata_json": "TEXT",
                    "answer_payload_json": "TEXT",
                    "evaluation_status": "TEXT",
                    "timing_status": "TEXT",
                },
            )

    def upsert_candidate(
        self,
        candidate_id: str,
        email: str,
        password_hash: str,
        candidate_name: str,
        job_title: str,
        jd_text: str,
        resume_text: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO candidates (
                    candidate_id, email, password_hash, candidate_name, job_title, jd_text, resume_text, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(candidate_id) DO UPDATE SET
                    email = excluded.email,
                    password_hash = excluded.password_hash,
                    candidate_name = excluded.candidate_name,
                    job_title = excluded.job_title,
                    jd_text = excluded.jd_text,
                    resume_text = excluded.resume_text
                """,
                (
                    candidate_id,
                    email.strip().lower(),
                    password_hash,
                    candidate_name,
                    job_title,
                    jd_text,
                    resume_text,
                    _utc_now(),
                ),
            )

    def get_candidate_by_identifier(self, identifier: str) -> Optional[Dict[str, Any]]:
        ident = identifier.strip()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM candidates
                WHERE lower(email) = lower(?) OR candidate_id = ?
                LIMIT 1
                """,
                (ident, ident),
            ).fetchone()
        return dict(row) if row else None

    def get_candidate_by_id(self, candidate_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM candidates WHERE candidate_id = ? LIMIT 1",
                (candidate_id,),
            ).fetchone()
        return dict(row) if row else None

    def create_auth_token(self, token: str, candidate_id: str, expires_at_iso: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO auth_tokens (token, candidate_id, expires_at, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (token, candidate_id, expires_at_iso, _utc_now()),
            )

    def get_candidate_by_token(self, token: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT c.*, t.expires_at
                FROM auth_tokens t
                JOIN candidates c ON c.candidate_id = t.candidate_id
                WHERE t.token = ?
                LIMIT 1
                """,
                (token,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] <= _utc_now():
                conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))
                return None
        return dict(row)

    def delete_auth_token(self, token: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))

    def get_latest_session_for_candidate(self, candidate_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM sessions WHERE candidate_id = ? ORDER BY created_at DESC LIMIT 1",
                (candidate_id,),
            ).fetchone()
        if not row:
            return None
        return self.get_session(row["id"])

    def create_session(
        self,
        session_id: str,
        candidate_name: str,
        jd_text: str,
        resume_text: str,
        config: Optional[Dict[str, Any]] = None,
        candidate_id: Optional[str] = None,
        job_title: Optional[str] = None,
    ) -> Dict[str, Any]:
        created_at = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    id, candidate_id, candidate_name, job_title, jd_text, resume_text, config_json, status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'uploaded', ?, ?)
                """,
                (
                    session_id,
                    candidate_id,
                    candidate_name,
                    job_title,
                    jd_text,
                    resume_text,
                    json.dumps(config) if config else None,
                    created_at,
                    created_at,
                ),
            )
        return self.get_session(session_id)  # type: ignore[return-value]

    def update_analysis(self, session_id: str, analysis: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET analysis_json = ?, status = CASE WHEN status = 'uploaded' THEN 'analyzed' ELSE status END, updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(analysis), _utc_now(), session_id),
            )

    def save_interview_plan(
        self,
        session_id: str,
        config: Dict[str, Any],
        plan: Dict[str, Any],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET config_json = ?, interview_plan_json = ?, status = 'planned', updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(config), json.dumps(plan), _utc_now(), session_id),
            )

    def update_report(self, session_id: str, report: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET report_json = ?, status = 'completed', updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(report), _utc_now(), session_id),
            )

    def append_frame_note(self, session_id: str, note: str) -> None:
        session = self.get_session(session_id)
        if not session:
            return
        notes = session.get("frame_notes", [])
        notes.append(note)
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET frame_notes_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(notes[-20:]), _utc_now(), session_id),
            )

    def save_webcam_consent(self, session_id: str, consent: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET webcam_consent_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(consent), _utc_now(), session_id),
            )

    def save_observations(self, session_id: str, observations: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET observations_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(observations), _utc_now(), session_id),
            )

    def save_question_timings(self, session_id: str, timings: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET question_timings_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(timings), _utc_now(), session_id),
            )

    def save_monitoring(
        self, session_id: str, events: List[Dict[str, Any]], summary: Dict[str, Any]
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET monitoring_events_json = ?, monitoring_summary_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(events), json.dumps(summary), _utc_now(), session_id),
            )

    def save_draft(self, session_id: str, question_id: str, draft: Dict[str, Any]) -> None:
        session = self.get_session(session_id)
        if not session:
            return
        drafts = dict(session.get("drafts") or {})
        drafts[question_id] = draft
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET drafts_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(drafts), _utc_now(), session_id),
            )

    def delete_observations(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET observations_json = NULL, frame_notes_json = '[]', updated_at = ?
                WHERE id = ?
                """,
                (_utc_now(), session_id),
            )

    def add_turn(
        self,
        session_id: str,
        question: str,
        topic: Optional[str],
        answer: str,
        diagram_analysis: Optional[str],
        evaluation: Dict[str, Any],
        question_id: Optional[str] = None,
        assessment_type: Optional[str] = None,
        required_input_type: Optional[str] = None,
        question_metadata: Optional[Dict[str, Any]] = None,
        answer_payload: Optional[Dict[str, Any]] = None,
        evaluation_status: Optional[str] = None,
        timing_status: Optional[str] = None,
    ) -> Dict[str, Any]:
        created_at = _utc_now()
        with self._connect() as conn:
            # If resubmitting the same structured question_id, replace previous attempt cleanly
            if question_id:
                conn.execute(
                    "DELETE FROM turns WHERE session_id = ? AND question_id = ?",
                    (session_id, question_id),
                )
            cursor = conn.execute(
                """
                INSERT INTO turns (
                    session_id, question, topic, answer, diagram_analysis, evaluation_json,
                    created_at, question_id, assessment_type, required_input_type,
                    question_metadata_json, answer_payload_json, evaluation_status, timing_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    question,
                    topic,
                    answer,
                    diagram_analysis,
                    json.dumps(evaluation),
                    created_at,
                    question_id,
                    assessment_type,
                    required_input_type,
                    json.dumps(question_metadata) if question_metadata else None,
                    json.dumps(answer_payload) if answer_payload else None,
                    evaluation_status or evaluation.get("evaluation_status"),
                    timing_status,
                ),
            )
            conn.execute(
                "UPDATE sessions SET status = 'interviewing', updated_at = ? WHERE id = ? AND status != 'completed'",
                (_utc_now(), session_id),
            )
            turn_id = cursor.lastrowid
        return {
            "id": turn_id,
            "session_id": session_id,
            "question_id": question_id,
            "assessment_type": assessment_type,
            "required_input_type": required_input_type,
            "question": question,
            "topic": topic,
            "answer": answer,
            "diagram_analysis": diagram_analysis,
            "question_metadata": question_metadata,
            "answer_payload": answer_payload,
            "evaluation": evaluation,
            "evaluation_status": evaluation_status or evaluation.get("evaluation_status"),
            "timing_status": timing_status,
            "created_at": created_at,
        }

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                return None
            turns_rows = conn.execute(
                "SELECT * FROM turns WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()

        turns = []
        for t in turns_rows:
            turns.append(
                {
                    "id": t["id"],
                    "session_id": t["session_id"],
                    "question_id": t["question_id"],
                    "assessment_type": t["assessment_type"],
                    "required_input_type": t["required_input_type"],
                    "question": t["question"],
                    "topic": t["topic"],
                    "answer": t["answer"],
                    "diagram_analysis": t["diagram_analysis"],
                    "question_metadata": (
                        json.loads(t["question_metadata_json"])
                        if t["question_metadata_json"]
                        else None
                    ),
                    "answer_payload": (
                        json.loads(t["answer_payload_json"])
                        if t["answer_payload_json"]
                        else None
                    ),
                    "evaluation": json.loads(t["evaluation_json"]) if t["evaluation_json"] else None,
                    "evaluation_status": t["evaluation_status"],
                    "timing_status": t["timing_status"] if "timing_status" in t.keys() else None,
                    "created_at": t["created_at"],
                }
            )

        row_keys = set(row.keys())
        return {
            "id": row["id"],
            "candidate_id": row["candidate_id"] if "candidate_id" in row_keys else None,
            "candidate_name": row["candidate_name"],
            "job_title": row["job_title"] if "job_title" in row_keys else None,
            "jd_text": row["jd_text"],
            "resume_text": row["resume_text"],
            "config": json.loads(row["config_json"]) if row["config_json"] else None,
            "analysis": json.loads(row["analysis_json"]) if row["analysis_json"] else None,
            "interview_plan": (
                json.loads(row["interview_plan_json"])
                if row["interview_plan_json"]
                else None
            ),
            "report": json.loads(row["report_json"]) if row["report_json"] else None,
            "frame_notes": json.loads(row["frame_notes_json"] or "[]"),
            "webcam_consent": (
                json.loads(row["webcam_consent_json"])
                if row["webcam_consent_json"]
                else None
            ),
            "observations": (
                json.loads(row["observations_json"])
                if row["observations_json"]
                else None
            ),
            "question_timings": (
                json.loads(row["question_timings_json"])
                if "question_timings_json" in row_keys and row["question_timings_json"]
                else {}
            ),
            "monitoring_events": (
                json.loads(row["monitoring_events_json"])
                if "monitoring_events_json" in row_keys and row["monitoring_events_json"]
                else []
            ),
            "monitoring_summary": (
                json.loads(row["monitoring_summary_json"])
                if "monitoring_summary_json" in row_keys and row["monitoring_summary_json"]
                else None
            ),
            "drafts": (
                json.loads(row["drafts_json"])
                if "drafts_json" in row_keys and row["drafts_json"]
                else {}
            ),
            "status": row["status"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "turns": turns,
        }

    def list_sessions(self, limit: int = 25) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, candidate_name, status, created_at, analysis_json, report_json FROM sessions ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        items = []
        for r in rows:
            analysis = json.loads(r["analysis_json"]) if r["analysis_json"] else None
            report = json.loads(r["report_json"]) if r["report_json"] else None
            items.append(
                {
                    "id": r["id"],
                    "candidate_name": r["candidate_name"],
                    "status": r["status"],
                    "created_at": r["created_at"],
                    "match_score": analysis.get("match_score") if analysis else None,
                    "overall_score": report.get("overall_score") if report else None,
                    "recommendation": (
                        report.get("recommendation") or report.get("decision_support_status")
                        if report
                        else None
                    ),
                }
            )
        return items
