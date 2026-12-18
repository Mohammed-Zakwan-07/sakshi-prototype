# AI Interview Platform

> For full technical documentation, architecture details, API reference, and change log, see [PROJECT.md](PROJECT.md).

Full-stack technical interview platform with a strict model-isolation boundary:

```text
React (Vite + Tailwind) ──▶ Local FastAPI (PyMuPDF + SQLite + HTTPX) ──▶ Google Colab FastAPI (T4 GPU + ngrok)
```

- **Local Laptop:** Runs only the React UI and Python FastAPI orchestration server. **Zero AI model weights, PyTorch, Transformers, or Whisper packages are installed locally.**
- **Google Colab:** Runs `Qwen2.5-3B-Instruct`, `Faster-Whisper small.en`, `Qwen2.5-VL-3B-Instruct`, and optional `MediaPipe` frame analysis behind an authenticated ngrok HTTPS tunnel.

## Project Structure

```text
ai-interview-platform/
├── frontend/                  # React + Vite + Tailwind CSS + Axios
│   ├── src/
│   │   ├── api/client.js      # Talks ONLY to local FastAPI
│   │   ├── components/
│   │   └── pages/             # Upload, Analysis, Interview, Results
│   └── package.json
├── backend/                   # Local FastAPI + PyMuPDF + SQLite + HTTPX
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── schemas/
│   ├── services/
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── colab/
│   ├── ai_inference_server.ipynb
│   └── README.md
├── test_requests.http
└── README.md
```

## Exact Setup & Run Sequence

### 1. Start Google Colab Inference Server (Remote GPU)

1. Open [Google Colab](https://colab.research.google.com/).
2. Upload `colab/ai_inference_server.ipynb`.
3. Select **Runtime -> Change runtime type -> T4 GPU**.
4. Run **Cells 1 through 7** in order (enter your `NGROK_AUTH_TOKEN` when prompted).
5. Copy the printed `https://....ngrok-free.app` URL.

### 2. Configure & Start Local FastAPI Backend

```powershell
cd ai-interview-platform\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` and paste your Colab ngrok URL:

```env
COLAB_BASE_URL=https://your-tunnel-url.ngrok-free.app
COLAB_API_KEY=change-me-local-colab-secret
```

Start the local backend:

```powershell
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Start React Frontend

In a second terminal:

```powershell
cd ai-interview-platform\frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The top banner shows whether your local backend can reach the Colab GPU tunnel.

## Running Local Backend Tests

```powershell
cd ai-interview-platform\backend
pytest -v
```

> Note: Local tests verify PDF extraction (PyMuPDF), SQLite persistence, disconnected-Colab 503 handling, and mocked end-to-end orchestration. Live GPU inference is executed only inside Google Colab.
