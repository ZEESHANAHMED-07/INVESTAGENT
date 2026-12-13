const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(status, message, retryAfter = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

function buildFriendlyMessage(status, detail, retryAfter) {
  if (status === 401) {
    return "Authentication failed (401): your API key is missing, invalid, or disabled. Please sign in again.";
  }
  if (status === 413) {
    return "File too large (413): the uploaded PDF exceeds the server's maximum allowed size.";
  }
  if (status === 429) {
    const wait = retryAfter ? `${retryAfter} seconds` : "a moment";
    return `Rate limit exceeded (429). Please retry after ${wait}.`;
  }
  if (detail) {
    return typeof detail === "string" ? detail : JSON.stringify(detail);
  }
  return `Request failed with status ${status}.`;
}

export async function apiRequest(path, { method = "GET", apiKey = null, body = null, isFormData = false } = {}) {
  const headers = {};
  if (apiKey) {
    headers["X-API-Key"] = apiKey;
  }
  if (body && !isFormData) {
    headers["Content-Type"] = "application/json";
  }

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body ? (isFormData ? body : JSON.stringify(body)) : undefined,
    });
  } catch {
    throw new ApiError(0, `Unable to reach the InvestAgent API at ${API_BASE}. Check that the backend server is running.`);
  }

  const retryAfter = res.headers.get("Retry-After");
  let payload = null;
  try {
    payload = await res.json();
  } catch {
    payload = null;
  }

  if (!res.ok) {
    const detail = payload && payload.detail ? payload.detail : null;
    throw new ApiError(res.status, buildFriendlyMessage(res.status, detail, retryAfter), retryAfter);
  }

  return payload;
}

export function getHealth() {
  return apiRequest("/health");
}

export function runResearch(apiKey, query) {
  return apiRequest("/research", { method: "POST", apiKey, body: { query } });
}

export function listDocuments(apiKey) {
  return apiRequest("/documents", { apiKey });
}

export function uploadDocument(apiKey, file) {
  const form = new FormData();
  form.append("file", file);
  return apiRequest("/documents", { method: "POST", apiKey, body: form, isFormData: true });
}

export function deleteDocument(apiKey, documentId) {
  return apiRequest(`/documents/${encodeURIComponent(documentId)}`, { method: "DELETE", apiKey });
}

export function searchDocuments(apiKey, { query, document_id = null, top_k = 5 }) {
  return apiRequest("/documents/search", {
    method: "POST",
    apiKey,
    body: { query, document_id: document_id || null, top_k },
  });
}

export function getPreferences(apiKey) {
  return apiRequest("/me/preferences", { apiKey });
}

export function updatePreferences(apiKey, prefs) {
  return apiRequest("/me/preferences", { method: "PUT", apiKey, body: prefs });
}

export function listHistory(apiKey, { limit = 10, offset = 0 } = {}) {
  return apiRequest(`/me/history?limit=${limit}&offset=${offset}`, { apiKey });
}

export function deleteHistory(apiKey, historyId) {
  return apiRequest(`/me/history/${encodeURIComponent(historyId)}`, { method: "DELETE", apiKey });
}

export function getPriceSeries(apiKey, ticker, period = "6mo") {
  return apiRequest(`/prices/${encodeURIComponent(ticker)}?period=${encodeURIComponent(period)}`, { apiKey });
}
