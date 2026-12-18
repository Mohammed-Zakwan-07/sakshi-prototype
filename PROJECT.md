# SAKSHI — Technical Documentation & Project Reference

> **Mandatory Maintenance Rule:** Every developer or AI agent working on Sakshi must read `PROJECT.md` before making modifications. After every meaningful implementation change, update the relevant documentation and add an entry to the change log. Keep the architecture, setup instructions, directory structure, known issues and implementation status accurate.

---

## 1. Project Overview and Purpose
**Sakshi** is a full-stack technical interview and assessment prototype for entry-level software engineers. It evaluates candidates across four structured modules—**Coding**, **HR Behavioural (Voice)**, **System Architecture (Diagram)**, and **Written Expression**—using only open-source AI models running remotely on Google Colab with strict local model isolation.

---

## 2. System Architecture
Sakshi enforces a strict boundary between the local web application and remote GPU inference:
- **Local Machine:** Runs the React UI (`frontend/`) and FastAPI orchestration server (`backend/`) with SQLite and PyMuPDF. Zero AI model weights or PyTorch/Transformers/Whisper libraries are installed locally.
- **Google Colab (T4 GPU):** Runs all AI models inside `colab/ai_inference_server.ipynb` behind an `X-API-Key`-authenticated `ngrok` HTTPS tunnel.

```mermaid
flowchart LR
    Candidate["Candidate Browser (React + Vite + MediaPipe)"] -->|HTTPS/JSON + Bearer Token| Backend["Local FastAPI Backend (Orchestration + SQLite + PyMuPDF)"]
    Backend -->|HTTPS + X-API-Key via ngrok| Colab["Google Colab T4 GPU Server (FastAPI)"]
    Backend -->|Optional HTTP Sandbox| Sandbox["Isolated HTTP Code Sandbox"]
    Colab --> LLM["Qwen2.5-3B-Instruct (4-bit)"]
    Colab --> VL["Qwen2.5-VL-3B-Instruct (4-bit)"]
    Colab --> Whisper["Faster-Whisper small.en"]
```

---

## 3. Technology Stack and AI Models
| Layer | Technologies |
|---|---|
| **Frontend** | React 18, Vite, Tailwind CSS, React Router, Axios, `@monaco-editor/react`, `@mediapipe/tasks-vision`, `lucide-react` |
| **Backend** | Python 3.13+, FastAPI, Uvicorn, HTTPX, Pydantic v2 (`pydantic-settings`), PyMuPDF (`pymupdf`), SQLite, Pytest |
| **Remote AI (Colab)** | `Qwen2.5-3B-Instruct` (text generation & evaluation), `Qwen2.5-VL-3B-Instruct` (diagram vision & evaluation), `Faster-Whisper small.en` (speech transcription), `bitsandbytes` (4-bit quantization), `pyngrok` |

---

## 4. Important Directory and File Structure
```text
sakshi-prototype/
├── PROJECT.md                          # Central technical documentation (this file)
├── README.md                           # Quickstart setup & run sequence
├── test_requests.http                  # Sample HTTP requests for manual testing
├── colab/
│   ├── ai_inference_server.ipynb       # Remote GPU FastAPI inference server
│   └── README.md                       # Colab execution & troubleshooting guide
├── frontend/
│   ├── .env.example                    # Frontend API URL template
│   ├── package.json                    # Frontend dependencies & scripts
│   └── src/
│       ├── App.jsx                     # Auth state & React Router setup
│       ├── api/client.js               # Axios client & section-wise plan builder
│       ├── components/
│       │   ├── ColabStatusBanner.jsx   # Remote Colab tunnel health indicator
│       │   └── assessments/
│       │       ├── CodeEditor.jsx      # Monaco Python editor
│       │       ├── VoiceRecorder.jsx   # Audio recorder for HR Behavioural
│       │       ├── DiagramCanvas.jsx   # HTML5 canvas + PNG upload for Architecture
│       │       ├── WritingEditor.jsx   # Written expression editor with word counter
│       │       └── WebcamObserver.jsx  # Consent-gated MediaPipe gaze/head tracker
│       └── pages/
│           ├── LoginPage.jsx
│           ├── DashboardPage.jsx
│           ├── InstructionsPage.jsx
│           ├── InterviewPage.jsx
│           └── ResultsPage.jsx
└── backend/
    ├── main.py                         # FastAPI app, auth, session, submission & report routes
    ├── config.py                       # Environment-driven settings (pydantic-settings)
    ├── database.py                     # SQLite persistence & non-destructive migrations
    ├── candidates.json                 # Pre-seeded sample/demo candidate profiles
    ├── common_jd.md                    # Standardised entry-level JD reference
    ├── generate_passwords.py           # Helper for PBKDF2 password hashes
    ├── requirements.txt                # Local Python dependencies (no AI/ML weights)
    ├── schemas/interview.py            # Pydantic request/response & evaluation schemas
    ├── services/
    │   ├── auth_service.py             # PBKDF2-HMAC-SHA256 verification & JSON loader
    │   ├── colab_client.py             # Async HTTPX client for Colab endpoints
    │   ├── code_sandbox.py             # Isolated Python test harness (`disabled` | `http`)
    │   ├── evaluators.py               # Section-specific rubric & evidence-grounded evaluators
    │   ├── observation_service.py      # Neutral, non-scored webcam observation aggregator
    │   ├── pdf_service.py              # PyMuPDF text extraction for uploaded PDFs
    │   ├── report_service.py           # Structured final report builder
    │   └── speech_metrics.py           # Deterministic Whisper transcript metrics
    ├── utils/
    │   └── resume_parser.py            # Standalone deterministic PDF-to-JSON resume parser
    └── tests/
        └── test_backend.py             # Pytest suite (mocked Colab + SQLite + sandbox)
```

---

## 5. Complete Candidate Journey
1. **Login (`/login`):** Candidate authenticates with demo email/ID and password (`POST /api/auth/login`), receiving a bearer token stored in `localStorage`.
2. **Dashboard (`/`):** Displays candidate profile, common JD role, and session status (`GET /api/auth/me`). Candidate clicks Start/Resume (`POST /api/candidate/start`).
3. **Instructions (`/instructions`):** Candidate reviews rules, grants or declines optional webcam observation consent (`POST /api/sessions/{id}/webcam-consent`), and triggers section-wise question generation (`generatePlanSectionWise`).
4. **Interview (`/interview/:sessionId`):** Candidate completes one question at a time across the configured sections. Drafts auto-save, server-enforced timers track completion/timeout, and tab/focus monitoring events are logged.
5. **Results (`/results/:sessionId`):** Once all questions are submitted/skipped/timed out, the candidate can view the structured final report (`POST /api/sessions/{id}/structured-report` / `GET /api/sessions/{id}/report`).

---

## 6. Assessment Modules
1. **Coding (`CodeEditor.jsx` + `evaluate_coding`):** Python problem with starter code and test cases. Runs in an isolated HTTP sandbox when `CODE_SANDBOX_MODE=http`, or uses static LLM rubric review when `CODE_SANDBOX_MODE=disabled` (or candidate submission-only mode).
2. **HR Behavioural (`VoiceRecorder.jsx` + `evaluate_hr_voice`):** Spoken response recorded in browser, transcribed by `Faster-Whisper` on Colab, enriched with deterministic `speech_metrics.py` (WPM, pauses, filler words; accents are never penalized), and evaluated against rubric criteria. Requires active webcam monitoring for candidates.
3. **System Architecture (`DiagramCanvas.jsx` + `evaluate_architecture`):** Candidate draws boxes, arrows, and text labels on an HTML5 canvas. PNG is uploaded to `/diagram` -> Colab `Qwen2.5-VL-3B-Instruct` (`interpret_diagram_bytes`) -> saved to session draft -> evaluated against expected components and directional relationships on `/submit`.
4. **Written Expression (`WritingEditor.jsx` + `evaluate_written_expression`):** Technical writing prompt with word-limit validation and rubric-weighted LLM scoring.

---

## 7. Frontend, Backend, and Colab Responsibilities
- **Frontend:** UI rendering, Monaco/Canvas/Audio/MediaPipe capture, draft debouncing, timer display, and communicating exclusively with the local FastAPI backend.
- **Backend:** Authentication, candidate-session isolation, SQLite persistence, PDF text extraction, deterministic speech/observation aggregation, sandbox gateway, rubric validation/score clamping, and Colab HTTPX proxying.
- **Colab:** GPU model lifecycle (`ModelManager` with 4-bit quantization and VRAM cleanup), prompt execution, JSON extraction, Whisper transcription, and Qwen-VL image interpretation.

---

## 8. AI Inference and Evaluation Pipeline
- Questions are generated per section via `POST /api/sessions/{id}/plan/question` using the session's `jd_text` and `resume_text`, validated for completeness, and committed via `/plan/commit`.
- Evaluations combine deterministic grounding (test pass rates, speech metrics, diagram component/relationship coverage caps, word-limit checks) with structured JSON criterion scores from Qwen2.5/Qwen2.5-VL.
- Webcam observations (`observation_service.py`) are strictly **non-scored** and informational only.

---

## 9. Database Tables and Relationships (`backend/database.py`)
- **`candidates`**: `candidate_id` (PK), `email` (unique), `password_hash`, `candidate_name`, `job_title`, `jd_text`, `resume_text`, `created_at`.
- **`auth_tokens`**: `token` (PK), `candidate_id` (FK -> `candidates.candidate_id` ON DELETE CASCADE), `expires_at`, `created_at`.
- **`sessions`**: `id` (PK), `candidate_id`, `candidate_name`, `job_title`, `jd_text`, `resume_text`, `analysis_json`, `config_json`, `interview_plan_json`, `report_json`, `frame_notes_json`, `webcam_consent_json`, `observations_json`, `question_timings_json`, `monitoring_events_json`, `monitoring_summary_json`, `drafts_json`, `status`, `created_at`, `updated_at`.
- **`turns`**: `id` (PK), `session_id` (FK -> `sessions.id` ON DELETE CASCADE), `question_id`, `assessment_type`, `required_input_type`, `question`, `topic`, `answer`, `diagram_analysis`, `question_metadata_json`, `answer_payload_json`, `evaluation_json`, `evaluation_status`, `timing_status`, `created_at`.

---

## 10. Important API Endpoints (`backend/main.py`)
- **Health & Config:** `GET /api/health`, `GET /api/config`
- **Auth & Candidate:** `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `POST /api/candidate/start`
- **Sessions & Planning:** `GET /api/sessions`, `POST /api/sessions/upload` (internal only), `GET /api/sessions/{id}`, `POST /api/sessions/{id}/analyze`, `POST /api/sessions/{id}/plan/question`, `POST /api/sessions/{id}/plan/commit`, `GET /api/sessions/{id}/current-question`
- **Assessment Actions:** `POST /api/sessions/{id}/code/run`, `POST /api/sessions/{id}/questions/{qid}/audio`, `POST /api/sessions/{id}/questions/{qid}/diagram`, `POST /api/sessions/{id}/questions/{qid}/draft`, `POST /api/sessions/{id}/questions/{qid}/submit`, `POST /api/sessions/{id}/questions/{qid}/skip`, `POST /api/sessions/{id}/questions/{qid}/timeout`
- **Monitoring & Reports:** `POST /api/sessions/{id}/monitoring`, `POST /api/sessions/{id}/webcam-consent`, `POST /api/sessions/{id}/observations`, `POST /api/sessions/{id}/structured-report`, `GET /api/sessions/{id}/report`

---

## 11. Resume Processing and PDF-to-JSON Workflow
- **Session Upload Path:** `POST /api/sessions/upload` uses `backend/services/pdf_service.py` (`extract_text_from_pdf`) via PyMuPDF to extract raw text from uploaded JD/resume PDFs.
- **Standalone Utility:** `backend/utils/resume_parser.py` converts a PDF resume into a standardized JSON structure (`personal_information`, `professional_summary`, `education`, `technical_skills`, `programming_languages`, `frameworks_and_tools`, `projects`, `work_experience`, `internships`, `certifications`, `achievements`) using deterministic PyMuPDF extraction, whitespace cleanup, null/empty-array defaults, corrupted PDF handling, and explicit `OCRRequiredError` reporting for image-only PDFs.
  - CLI example: `python -m utils.resume_parser path/to/resume.pdf --output parsed_resume.json`

---

## 12. Environment Variables and Configuration
- **Backend (`backend/.env`, never commit secrets):**
  - `COLAB_BASE_URL` — Active Colab ngrok HTTPS URL
  - `COLAB_API_KEY` — Shared secret matching Colab notebook Cell 3
  - `DATABASE_PATH` — SQLite file path (default `./interview_platform.db`)
  - `CANDIDATES_FILE` — Path to candidate JSON (default `./candidates.json`)
  - `AUTH_TOKEN_TTL_HOURS` — Bearer token lifetime (default `24`)
  - `INTERNAL_API_KEY` — Optional key for internal/admin endpoints
  - `CORS_ORIGINS` — Comma-separated allowed frontend origins
  - `REQUEST_TIMEOUT_SECONDS` — Colab HTTPX timeout (default `120.0`)
  - `INTERVIEW_SECTION_ORDER` — Comma-separated section order
  - `INTERVIEW_SECTION_COUNTS` — JSON map of questions per section
  - `DEFAULT_DIFFICULTY` — Default question difficulty (`medium`)
  - `CODE_SANDBOX_MODE` — `"disabled"` or `"http"`
  - `CODE_SANDBOX_URL`, `CODE_SANDBOX_API_KEY`, `CODE_SANDBOX_TIMEOUT_SECONDS`, `CODE_SANDBOX_MEMORY_MB`
- **Frontend (`frontend/.env`):**
  - `VITE_API_BASE_URL` — Local backend URL (defaults to `http://localhost:5000` in `client.js` if unset; `frontend/.env.example` uses `http://localhost:8000`)

---

## 13. Installation and Execution Instructions
1. **Colab GPU Server:** Open `colab/ai_inference_server.ipynb` in Google Colab (T4 GPU), run Cells 1–7, and copy the printed `ngrok` URL into `backend/.env` as `COLAB_BASE_URL`.
2. **Local Backend:**
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn main:app --reload --host 0.0.0.0 --port 8000
   ```
3. **Local Frontend:**
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
4. **Backend Tests:**
   ```powershell
   cd backend
   pytest -v
   ```

---

## 14. Known Issues and Limitations
- **Colab Session Ephemerality:** Free-tier Colab/ngrok tunnels time out when idle, requiring Cell 7 re-execution and `COLAB_BASE_URL` updates.
- **Image-Based PDFs:** Neither `pdf_service.py` nor `utils/resume_parser.py` performs OCR; image-only PDFs raise `OCRRequiredError` in `resume_parser.py`.
- **Frontend Dependencies:** `frontend/node_modules` must be installed (`npm install`) before `npm run dev` or `npm run build` can run.
- **Live Colab Verification:** Diagram evaluation (`Qwen2.5-VL-3B-Instruct`), Whisper transcription, and live LLM calls require an active Colab GPU tunnel and cannot be executed in offline local tests.

---

## 15. Chronological Change Log
- **2026-12-18:**
  - Removed Docker execution mode and all Docker references from `backend/services/code_sandbox.py`, `backend/config.py`, `backend/.env`, and `backend/tests/test_backend.py` (preserving `disabled` and `http` sandbox modes).
  - Audited diagram evaluation pipeline (`DiagramCanvas.jsx` -> `main.py` -> `evaluators.py` -> `colab_client.py` -> `ai_inference_server.ipynb`); confirmed local pipeline and schemas match and left working implementation untouched.
  - Introduced a standardised entry-level Job Description (`backend/common_jd.md`) and applied it uniformly across all 10 sample profiles in `backend/candidates.json`.
  - Expanded all 10 sample/demo candidate resumes in `backend/candidates.json` with structured personal, educational, project, internship, certification, achievement, and extracurricular details.
  - Created standalone deterministic PDF-to-JSON utility at `backend/utils/resume_parser.py`.
  - Audited `frontend/src/api/client.js` and kept default `API_BASE_URL` fallback on port `5000` (matching local dev server) while `frontend/.env.example` documents `8000`.
  - Created `PROJECT.md` and linked it from `README.md`.
