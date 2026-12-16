import axios from "axios";

// React communicates ONLY with the local FastAPI backend.
// Never call Google Colab directly from the browser.
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:5000";

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 180000,
});

const SECTION_TITLES = {
  coding: "Coding Assessment",
  hr_behavioral: "HR & Behavioral",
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
    onProgress?.(`Generating ${label} (${idx + 1}/${tasks.length}) via Colab...`);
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

  onProgress?.("Saving structured assessment plan...");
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
