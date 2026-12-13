from typing import Any, Dict, List, Optional
import httpx


class ColabConnectionError(Exception):
    """Raised when Colab is unconfigured, unreachable, or returns an error."""

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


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
            )
        if resp.status_code >= 400:
            raise ColabConnectionError(
                f"Colab returned HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=502,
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
            )
        if resp.status_code >= 400:
            raise ColabConnectionError(
                f"Colab returned HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=502,
            )
        return resp.json()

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
