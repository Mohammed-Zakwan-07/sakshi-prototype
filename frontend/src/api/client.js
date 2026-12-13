import axios from "axios";

// React communicates ONLY with the local FastAPI backend.
// Never call Google Colab directly from the browser.
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:5000";

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 125000,
});

export function extractApiError(err) {
  if (err?.response?.data?.detail) {
    return err.response.data.detail;
  }
  if (err?.code === "ERR_NETWORK") {
    return (
      "Cannot reach local FastAPI backend at " +
      API_BASE_URL +
      ". Make sure uvicorn is running."
    );
  }
  return err?.message || "An unexpected error occurred.";
}
