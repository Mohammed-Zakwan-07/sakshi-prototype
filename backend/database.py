import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Lightweight SQLite persistence for interview sessions, turns, and reports."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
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

    def create_session(
        self,
        session_id: str,
        candidate_name: str,
        jd_text: str,
        resume_text: str,
    ) -> Dict[str, Any]:
        created_at = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (id, candidate_name, jd_text, resume_text, status, created_at)
                VALUES (?, ?, ?, ?, 'uploaded', ?)
                """,
                (session_id, candidate_name, jd_text, resume_text, created_at),
            )
        return self.get_session(session_id)  # type: ignore[return-value]

    def update_analysis(self, session_id: str, analysis: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET analysis_json = ?, status = 'analyzed'
                WHERE id = ?
                """,
                (json.dumps(analysis), session_id),
            )

    def update_report(self, session_id: str, report: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET report_json = ?, status = 'completed'
                WHERE id = ?
                """,
                (json.dumps(report), session_id),
            )

    def append_frame_note(self, session_id: str, note: str) -> None:
        session = self.get_session(session_id)
        if not session:
            return
        notes = session.get("frame_notes", [])
        notes.append(note)
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET frame_notes_json = ? WHERE id = ?",
                (json.dumps(notes[-20:]), session_id),
            )

    def add_turn(
        self,
        session_id: str,
        question: str,
        topic: Optional[str],
        answer: str,
        diagram_analysis: Optional[str],
        evaluation: Dict[str, Any],
    ) -> Dict[str, Any]:
        created_at = _utc_now()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO turns (session_id, question, topic, answer, diagram_analysis, evaluation_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    question,
                    topic,
                    answer,
                    diagram_analysis,
                    json.dumps(evaluation),
                    created_at,
                ),
            )
            conn.execute(
                "UPDATE sessions SET status = 'interviewing' WHERE id = ? AND status != 'completed'",
                (session_id,),
            )
            turn_id = cursor.lastrowid
        return {
            "id": turn_id,
            "session_id": session_id,
            "question": question,
            "topic": topic,
            "answer": answer,
            "diagram_analysis": diagram_analysis,
            "evaluation": evaluation,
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
                    "question": t["question"],
                    "topic": t["topic"],
                    "answer": t["answer"],
                    "diagram_analysis": t["diagram_analysis"],
                    "evaluation": json.loads(t["evaluation_json"]) if t["evaluation_json"] else None,
                    "created_at": t["created_at"],
                }
            )

        return {
            "id": row["id"],
            "candidate_name": row["candidate_name"],
            "jd_text": row["jd_text"],
            "resume_text": row["resume_text"],
            "analysis": json.loads(row["analysis_json"]) if row["analysis_json"] else None,
            "report": json.loads(row["report_json"]) if row["report_json"] else None,
            "frame_notes": json.loads(row["frame_notes_json"] or "[]"),
            "status": row["status"],
            "created_at": row["created_at"],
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
                    "recommendation": report.get("recommendation") if report else None,
                }
            )
        return items
