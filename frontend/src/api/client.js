import axios from "axios";

// React communicates ONLY with the local FastAPI backend.
// Never call Google Colab directly from the browser.
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 125000,
});

export function extractApiError(err) {
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    return detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
  }
  if (err?.code === "ECONNABORTED") {
    return "Request timed out while waiting for backend or Colab inference. Please retry.";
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
