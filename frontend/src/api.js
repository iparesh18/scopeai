// Every call to the FastAPI backend lives here — the frontend's "services" layer.
// Components never call fetch() directly; they call these functions.

export const API_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

// Turns FastAPI's error body into one readable sentence.
// 400/404/409/429/502 errors send { detail: "text" }; 422 validation errors send { detail: [{ msg }, ...] }.
function errorMessage(data, status) {
  if (data && typeof data.detail === "string") return data.detail;
  if (data && Array.isArray(data.detail)) return data.detail.map((item) => item.msg).join("; ");
  return `Request failed (HTTP ${status})`;
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, options);
  } catch {
    throw new Error(`Cannot reach the ScopeAI API at ${API_URL}. Is the backend running?`);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorMessage(data, response.status));
  return data;
}

// POST /briefs — multipart form with either `text` or `file` (a PDF).
export function createBrief({ text, file }) {
  const form = new FormData();
  if (file) form.append("file", file);
  else form.append("text", text);
  return request("/briefs", { method: "POST", body: form });
}

export function extractNeeds(briefId) {
  return request(`/briefs/${briefId}/extract`, { method: "POST" });
}

export function getQuestions(briefId) {
  return request(`/briefs/${briefId}/questions`);
}

// answers = [{ question_id, answer }]
export function saveAnswers(briefId, answers) {
  return request(`/briefs/${briefId}/answers`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answers }),
  });
}

// ---------------------------------------------------------------------------
// readEventStream — reads a Server-Sent Events (SSE) reply as it arrives.
// Why not the browser's built-in EventSource? It can only send GET requests,
// and these endpoints are POSTs (they create something). So we use fetch()
// and read the body piece by piece ourselves.
// How it works:
//   1. response.body.getReader() hands us chunks of bytes as the server sends them.
//   2. We decode them to text and keep a buffer, because one event can be split
//      across two chunks (or one chunk can hold several events).
//   3. Every complete event ends with a blank line ("\n\n"). For each one we read
//      its "event:" name and "data:" JSON. Lines starting with ":" are keep-alive
//      pings from the server and are skipped.
//   4. "progress" -> onProgress({ stage, message }), "done" -> resolve with the
//      result, "error" -> throw the same message a normal request would.
// ---------------------------------------------------------------------------
async function readEventStream(response, onProgress) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf("\n\n");

      let eventName = "message";
      let dataText = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataText += line.slice(5).trim();
      }
      if (!dataText) continue; // A keep-alive ping, or an empty block
      const data = JSON.parse(dataText);

      if (eventName === "progress") onProgress(data);
      else if (eventName === "done") return data;
      else if (eventName === "error") throw new Error(data.detail || `Request failed (HTTP ${data.status})`);
    }
  }
  throw new Error("The connection closed before the result arrived. Please try again.");
}

// POST a request that answers with a live SSE stream. Errors found before the
// stream starts (404, 400) come back as normal JSON errors, so they're handled the same way.
async function streamRequest(path, onProgress) {
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, { method: "POST", headers: { Accept: "text/event-stream" } });
  } catch {
    throw new Error(`Cannot reach the ScopeAI API at ${API_URL}. Is the backend running?`);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(errorMessage(data, response.status));
  }
  return readEventStream(response, onProgress);
}

// The slow AI steps stream their progress: onProgress gets { stage, message } updates.
export function createPlan(briefId, onProgress = () => {}) {
  return streamRequest(`/briefs/${briefId}/plan/stream`, onProgress);
}

export function createDocuments(briefId, onProgress = () => {}) {
  return streamRequest(`/briefs/${briefId}/documents/stream`, onProgress);
}

// draft = { high_level, detailed } — the edited scope. Returns the saved scope.
export function updateScope(briefId, draft) {
  return request(`/briefs/${briefId}/scope`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  });
}

// Newest first: [{ version, source, note, total_effort_hrs, estimated_timeline, feature_count, created_at, is_current }]
export function listScopeVersions(briefId) {
  return request(`/briefs/${briefId}/scope/versions`);
}

export function restoreScopeVersion(briefId, version) {
  return request(`/briefs/${briefId}/scope/versions/${version}/restore`, { method: "POST" });
}

// A plain link: the backend replies with Content-Disposition: attachment, so the browser downloads it.
export function documentDownloadUrl(briefId, docType, format) {
  return `${API_URL}/briefs/${briefId}/documents/${docType}?format=${format}`;
}
