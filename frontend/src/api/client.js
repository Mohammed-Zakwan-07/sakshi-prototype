import axios from "axios";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:5000";

const TOKEN_STORAGE_KEY = "sakshi_candidate_token";

export function getAuthToken() {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

export function setAuthToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_STORAGE_KEY, token);
    else localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
}

export function clearAuthToken() {
  setAuthToken("");
}

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 180000,
});

api.interceptors.request.use((config) => {
  const token = getAuthToken();
  if (token) {
    config.headers = config.headers || {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let unauthorizedHandler = null;
export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err?.response?.status === 401 && unauthorizedHandler) {
      const url = err?.config?.url || "";
      if (!url.includes("/api/auth/login")) {
        clearAuthToken();
        unauthorizedHandler();
      }
    }
    return Promise.reject(err);
  }
);

const SECTION_TITLES = {
  coding: "Coding Assessment",
  hr_behavioral: "HR & Behavioural",
  architecture: "System Architecture",
  written_expression: "Written Expression",
};

export async function generatePlanSectionWise(sessionId, config, onProgress) {
  const sectionOrder = config?.section_order || [
    "coding",
    "hr_behavioral",
    "architecture",
    "written_expression",
  ];
  const sectionCounts = config?.section_counts || {
    coding: 1,
    hr_behavioral: 1,
    architecture: 1,
    written_expression: 1,
  };
  const difficulty = config?.difficulty || "medium";

  const tasks = [];
  for (const section of sectionOrder) {
    const count = Number(sectionCounts[section] ?? 1);
    for (let i = 0; i < count; i++) {
      tasks.push(section);
    }
  }

  const questions = [];
  const existingQuestions = [];
  for (let idx = 0; idx < tasks.length; idx++) {
    const section = tasks[idx];
    const label = SECTION_TITLES[section] || section;
    onProgress?.(`Preparing ${label} (${idx + 1}/${tasks.length})...`);
    const res = await api.post(`/api/sessions/${sessionId}/plan/question`, {
      assessment_type: section,
      difficulty,
      question_index: idx + 1,
      existing_questions: existingQuestions,
    });
    questions.push(res.data);
    if (res.data?.question) {
      existingQuestions.push(res.data.question);
    }
  }

  onProgress?.("Finalising your assessment workspace...");
  const commitRes = await api.post(`/api/sessions/${sessionId}/plan/commit`, {
    config: {
      section_order: sectionOrder,
      section_counts: sectionCounts,
      difficulty,
    },
    questions,
  });
  return commitRes.data;
}

export function extractApiError(err) {
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    return detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
  }
  if (err?.code === "ECONNABORTED") {
    return "The request timed out. Please retry.";
  }
  if (err?.code === "ERR_NETWORK") {
    return "Cannot reach the assessment server. Please check your connection and retry.";
  }
  return err?.message || "An unexpected error occurred.";
}
