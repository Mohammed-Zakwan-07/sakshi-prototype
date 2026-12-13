# Google Colab AI Inference Server

This directory contains `ai_inference_server.ipynb`, which runs all AI models remotely on a Google Colab T4 GPU and exposes them to your local backend over a secure ngrok HTTPS tunnel.

> **Strict Model Boundary:** All model weights (`Qwen2.5-3B-Instruct`, `Faster-Whisper small.en`, `Qwen2.5-VL-3B-Instruct`) and GPU libraries (`torch`, `transformers`, `bitsandbytes`, `faster-whisper`, `mediapipe`) live and execute **only** inside Google Colab.

## Setup & Execution Order

1. Open [Google Colab](https://colab.research.google.com/).
2. Upload `ai_inference_server.ipynb` (**File -> Upload notebook**).
3. Select a GPU runtime: **Runtime -> Change runtime type -> T4 GPU**.
4. Get an ngrok authtoken from [dashboard.ngrok.com](https://dashboard.ngrok.com/get-started/your-authtoken) (free tier works).
5. Run the notebook cells **in order from Cell 1 to Cell 7**:
   - **Cell 1 — Check GPU Runtime**: Verifies a CUDA GPU (T4, ~15 GB VRAM) is attached.
   - **Cell 2 — Install Dependencies**: Installs `transformers`, `bitsandbytes`, `accelerate`, `qwen-vl-utils`, `faster-whisper`, `fastapi`, `uvicorn`, `pyngrok`, `mediapipe`, `opencv-python-headless`, and `pillow`.
   - **Cell 3 — Configuration & Secrets**: Sets `COLAB_API_KEY` (must match `COLAB_API_KEY` in `backend/.env`) and `NGROK_AUTH_TOKEN`. You can store both in Colab Secrets (`userdata`) or paste them into the cell prompts.
   - **Cell 4 — Model Manager & Memory Management**: Defines `ModelManager` with 4-bit NF4 quantization for Qwen2.5-3B-Instruct and Qwen2.5-VL-3B-Instruct, lazy/cached loading, and explicit VRAM cleanup (`gc.collect()` + `torch.cuda.empty_cache()`).
   - **Cell 5 — Core AI Inference Functions**: Implements candidate analysis, question generation, answer evaluation, final report generation, Whisper transcription, Qwen-VL diagram analysis, and optional MediaPipe frame analysis.
   - **Cell 6 — FastAPI Application**: Creates the FastAPI server with `X-API-Key` authentication and all inference endpoints.
   - **Cell 7 — Start FastAPI & ngrok Tunnel**: Launches Uvicorn on port `8000` in a background thread, opens the ngrok HTTPS tunnel, and prints the public URL.
6. Copy the printed `https://....ngrok-free.app` URL into `backend/.env` as `COLAB_BASE_URL`.

## Integrating Your Existing Qwen Notebook Code

If you already have working Qwen prompt templates or result-generation functions in another Colab notebook:

1. Locate **Cell 5 — Core AI Inference Functions** in `ai_inference_server.ipynb`.
2. Replace or adapt the prompt formatting or JSON parsing inside:
   - `analyze_candidate(jd_text, resume_text)`
   - `generate_next_question(jd_text, resume_text, history, question_count)`
   - `evaluate_answer(question, answer_text, jd_text, diagram_analysis)`
   - `generate_final_report(jd_text, resume_text, qa_history, frame_summaries)`
3. Keep the function signatures and return dictionary keys intact so the FastAPI endpoints (Cell 6) and local backend schemas continue to match.

## Troubleshooting

- **Out of Memory (CUDA OOM):** Call `POST /api/memory/clear` or restart the Colab runtime (**Runtime -> Restart session**) and re-run Cells 3–7. Note that `ModelManager` loads Qwen2.5-3B-Instruct and Qwen2.5-VL-3B-Instruct in 4-bit quantization (`BitsAndBytesConfig`) and supports unloading VL/LLM if needed.
- **401 Unauthorized from Colab:** Ensure `COLAB_API_KEY` in Cell 3 matches `COLAB_API_KEY` in `backend/.env`.
- **ngrok Tunnel Closed:** Colab sessions time out when idle. Re-run Cell 7 to open a fresh tunnel and update `COLAB_BASE_URL` in `backend/.env`.
