from typing import Any, Dict, List, Optional
import httpx


class ColabConnectionError(Exception):
    """Raised when Colab is unconfigured, unreachable, or returns an error."""

    def __init__(
        self,
        message: str,
        status_code: int = 503,
        upstream_status_code: Optional[int] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.upstream_status_code = upstream_status_code


class ColabClient:
    """HTTPX client for forwarding AI inference requests to the remote Google Colab FastAPI server."""

    def __init__(self, base_url: str, api_key: str, timeout_seconds: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url)

    def _headers(self) -> Dict[str, str]:
        return {
            "X-API-Key": self.api_key,
            "ngrok-skip-browser-warning": "true",
        }

    def _ensure_configured(self) -> None:
        if not self.is_configured:
            raise ColabConnectionError(
                "Colab URL is not configured. Start ai_inference_server.ipynb in Google Colab and set COLAB_BASE_URL in backend/.env.",
                status_code=503,
            )

    async def check_health(self) -> Dict[str, Any]:
        if not self.is_configured:
            return {
                "colab_configured": False,
                "colab_connected": False,
                "colab_url": None,
                "colab_error": "COLAB_BASE_URL is empty in backend/.env",
                "colab_memory": None,
            }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{self.base_url}/health", headers=self._headers())
            if resp.status_code != 200:
                return {
                    "colab_configured": True,
                    "colab_connected": False,
                    "colab_url": self.base_url,
                    "colab_error": f"Colab health returned HTTP {resp.status_code}",
                    "colab_memory": None,
                }
            data = resp.json()
            return {
                "colab_configured": True,
                "colab_connected": True,
                "colab_url": self.base_url,
                "colab_error": None,
                "colab_memory": data.get("memory"),
            }
        except httpx.RequestError as exc:
            return {
                "colab_configured": True,
                "colab_connected": False,
                "colab_url": self.base_url,
                "colab_error": f"Cannot reach Colab tunnel: {exc}",
                "colab_memory": None,
            }

    async def _post_json(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        self._ensure_configured()
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}{path}",
                    json=payload,
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            raise ColabConnectionError(
                f"Colab inference timed out after {self.timeout_seconds}s: {exc}",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise ColabConnectionError(
                f"Colab server is disconnected or unreachable ({exc}). Verify ngrok is running in Colab.",
                status_code=503,
            ) from exc

        if resp.status_code == 401:
            raise ColabConnectionError(
                "Colab rejected COLAB_API_KEY (401 Unauthorized). Check backend/.env.",
                status_code=502,
                upstream_status_code=401,
            )
        if resp.status_code == 422:
            detail = resp.text[:400]
            try:
                detail = resp.json().get("detail", detail)
            except Exception:
                pass
            raise ColabConnectionError(
                f"Colab validation error (HTTP 422): {detail}",
                status_code=422,
                upstream_status_code=422,
            )
        if resp.status_code >= 400:
            raise ColabConnectionError(
                f"Colab returned HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=502,
                upstream_status_code=resp.status_code,
            )
        return resp.json()

    async def _post_file(
        self,
        path: str,
        filename: str,
        content: bytes,
        content_type: str,
        form_data: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        self._ensure_configured()
        files = {"file": (filename, content, content_type)}
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}{path}",
                    files=files,
                    data=form_data or {},
                    headers=self._headers(),
                )
        except httpx.TimeoutException as exc:
            raise ColabConnectionError(
                f"Colab file inference timed out after {self.timeout_seconds}s: {exc}",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise ColabConnectionError(
                f"Colab server is disconnected or unreachable ({exc}).",
                status_code=503,
            ) from exc

        if resp.status_code == 401:
            raise ColabConnectionError(
                "Colab rejected COLAB_API_KEY (401 Unauthorized). Check backend/.env.",
                status_code=502,
                upstream_status_code=401,
            )
        if resp.status_code == 422:
            detail = resp.text[:400]
            try:
                detail = resp.json().get("detail", detail)
            except Exception:
                pass
            raise ColabConnectionError(
                f"Colab validation error (HTTP 422): {detail}",
                status_code=422,
                upstream_status_code=422,
            )
        if resp.status_code >= 400:
            raise ColabConnectionError(
                f"Colab returned HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=502,
                upstream_status_code=resp.status_code,
            )
        return resp.json()

    # --- Existing endpoints preserved ---

    async def analyze_candidate(self, jd_text: str, resume_text: str) -> Dict[str, Any]:
        return await self._post_json(
            "/api/analyze-candidate",
            {"jd_text": jd_text, "resume_text": resume_text},
        )

    async def generate_question(
        self,
        jd_text: str,
        resume_text: str,
        history: List[Dict[str, Any]],
        question_count: int,
    ) -> Dict[str, Any]:
        return await self._post_json(
            "/api/generate-question",
            {
                "jd_text": jd_text,
                "resume_text": resume_text,
                "history": history,
                "question_count": question_count,
            },
        )

    async def evaluate_answer(
        self,
        question: str,
        answer_text: str,
        jd_text: str,
        diagram_analysis: Optional[str] = None,
    ) -> Dict[str, Any]:
        return await self._post_json(
            "/api/evaluate-answer",
            {
                "question": question,
                "answer_text": answer_text,
                "jd_text": jd_text,
                "diagram_analysis": diagram_analysis,
            },
        )

    async def generate_final_report(
        self,
        jd_text: str,
        resume_text: str,
        qa_history: List[Dict[str, Any]],
        frame_summaries: List[str],
    ) -> Dict[str, Any]:
        return await self._post_json(
            "/api/final-report",
            {
                "jd_text": jd_text,
                "resume_text": resume_text,
                "qa_history": qa_history,
                "frame_summaries": frame_summaries,
            },
        )

    async def transcribe_audio(
        self, filename: str, content: bytes, content_type: str = "audio/webm"
    ) -> Dict[str, Any]:
        return await self._post_file("/api/transcribe", filename, content, content_type)

    async def analyze_diagram(
        self,
        filename: str,
        content: bytes,
        content_type: str = "image/png",
        context: str = "",
    ) -> Dict[str, Any]:
        return await self._post_file(
            "/api/analyze-diagram",
            filename,
            content,
            content_type,
            form_data={"context": context},
        )

    async def analyze_frame(
        self, filename: str, content: bytes, content_type: str = "image/jpeg"
    ) -> Dict[str, Any]:
        return await self._post_file("/api/analyze-frame", filename, content, content_type)

    # --- Structured assessment endpoints ---

    async def generate_assessment_question(
        self,
        jd_text: str,
        resume_text: str,
        skills: List[str],
        assessment_type: str,
        difficulty: str,
        existing_questions: List[str],
        validation_feedback: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "jd_text": jd_text,
            "resume_text": resume_text,
            "skills": skills,
            "assessment_type": assessment_type,
            "difficulty": difficulty,
            "existing_questions": existing_questions,
        }
        if validation_feedback:
            payload["validation_feedback"] = validation_feedback
        return await self._post_json("/api/generate-assessment-question", payload)

    async def evaluate_coding_solution(
        self,
        question: str,
        code: str,
        execution_summary: Dict[str, Any],
        jd_text: str,
        criteria: List[str],
    ) -> Dict[str, Any]:
        return await self._post_json(
            "/api/evaluate-coding",
            {
                "question": question,
                "code": code,
                "execution_summary": execution_summary,
                "jd_text": jd_text,
                "criteria": criteria,
            },
        )

    async def evaluate_hr_response(
        self,
        question: str,
        transcript: str,
        speech_metrics: Dict[str, Any],
        jd_text: str,
        rubric: List[str],
    ) -> Dict[str, Any]:
        return await self._post_json(
            "/api/evaluate-hr",
            {
                "question": question,
                "transcript": transcript,
                "speech_metrics": speech_metrics,
                "jd_text": jd_text,
                "rubric": rubric,
            },
        )

    async def interpret_diagram(
        self,
        filename: str,
        content: bytes,
        content_type: str = "image/png",
        question: str = "",
        expected_components: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        import json

        return await self._post_file(
            "/api/interpret-diagram",
            filename,
            content,
            content_type,
            form_data={
                "question": question,
                "expected_components_json": json.dumps(expected_components or []),
            },
        )

    async def evaluate_architecture_diagram(
        self,
        question: str,
        diagram_interpretation: Dict[str, Any],
        expected_components: List[str],
        expected_relationships: List[str],
        jd_text: str,
        criteria: List[str],
    ) -> Dict[str, Any]:
        return await self._post_json(
            "/api/evaluate-architecture",
            {
                "question": question,
                "diagram_interpretation": diagram_interpretation,
                "expected_components": expected_components,
                "expected_relationships": expected_relationships,
                "jd_text": jd_text,
                "criteria": criteria,
            },
        )

    async def evaluate_written_response(
        self,
        question: str,
        written_text: str,
        writing_subtype: str,
        rubric: List[Dict[str, Any]],
        word_count: int,
        word_limit: Optional[Dict[str, Any]],
        jd_text: str,
    ) -> Dict[str, Any]:
        return await self._post_json(
            "/api/evaluate-writing",
            {
                "question": question,
                "written_text": written_text,
                "writing_subtype": writing_subtype,
                "rubric": rubric,
                "word_count": word_count,
                "word_limit": word_limit,
                "jd_text": jd_text,
            },
        )

    async def synthesize_structured_report(
        self,
        jd_text: str,
        resume_text: str,
        category_summaries: List[Dict[str, Any]],
        qa_evidence: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return await self._post_json(
            "/api/final-report-structured",
            {
                "jd_text": jd_text,
                "resume_text": resume_text,
                "category_summaries": category_summaries,
                "qa_evidence": qa_evidence,
            },
        )
