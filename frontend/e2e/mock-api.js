// A fake ScopeAI backend for UI tests. page.route() intercepts the browser's fetch calls
// (like msw / nock in Node) and answers with the canned data below.

export const API = "http://127.0.0.1:8000";
export const BRIEF_ID = "11111111-2222-3333-4444-555555555555";

export const NEEDS = {
  goals: ["Let customers order online for pickup", "Shorten the morning queue"],
  target_users: ["Café customers", "Counter staff"],
  must_have_features: ["Online ordering", "Card payments via Stripe", "Staff order screen", "Ready notifications"],
  nice_to_have_features: ["Loyalty stamp card"],
  budget: "around $12,000",
  deadline: null,
  integrations: ["Stripe"],
};

export const QUESTIONS = [
  { id: "deadline", question: "Is there a date you need this live by?", why_it_matters: "Shapes the timeline.", answer: null },
  { id: "success_metrics", question: "How will you measure success?", why_it_matters: "Tells us what to polish.", answer: null },
];

export const SCOPE = {
  brief_id: BRIEF_ID,
  similar_past_projects: ["Crumb & Co - Bakery Ordering"],
  high_level: {
    summary_needs: ["Customers order and pay online, then pick up"],
    deliverables: ["Ordering web app", "Staff order screen"],
    core_stack: ["React + Vite", "FastAPI", "PostgreSQL", "Stripe"],
    total_effort_hrs: 120,
    estimated_timeline: "2-3 weeks",
  },
  detailed: {
    goals_and_users: ["Goal: shorter queues", "Users: customers and counter staff"],
    constraints: ["Budget around $12,000"],
    features_in_scope: [
      { feature_name: "Online ordering", description: "Browse the menu and order.", frontend_hrs: 30, backend_hrs: 20, ai_or_integration_hrs: 0, total_hrs: 50 },
      { feature_name: "Card payments", description: "Pay by card with Stripe.", frontend_hrs: 10, backend_hrs: 10, ai_or_integration_hrs: 20, total_hrs: 40 },
      { feature_name: "Staff order screen", description: "See and complete orders.", frontend_hrs: 15, backend_hrs: 15, ai_or_integration_hrs: 0, total_hrs: 30 },
    ],
    features_out_of_scope: ["Loyalty stamp card (later phase)"],
    tech_stack: [
      { layer: "Frontend", technology: "React + Vite", reason: "Fast mobile web app." },
      { layer: "Payments", technology: "Stripe", reason: "Client already uses it." },
    ],
    timeline_breakdown: ["Weeks 1-2: Ordering ready for review", "Week 3: Payments and staff screen ready"],
    risks_and_assumptions: ["Assumes the April launch date"],
  },
};

export const DOCUMENTS = {
  internal_spec: {
    project_title: "Bloom & Brew Online Ordering",
    executive_summary: "A mobile web app for ordering ahead, built on React and FastAPI with Stripe.",
    goals_and_users: ["Shorter queues", "Customers and staff"],
    features_in_scope: SCOPE.detailed.features_in_scope,
    features_out_of_scope: ["Loyalty stamp card"],
    tech_stack: SCOPE.detailed.tech_stack,
    total_effort_hrs: 120,
    timeline_breakdown: SCOPE.detailed.timeline_breakdown,
    risks_and_assumptions: ["April launch is tight"],
  },
  client_document: {
    project_title: "Bloom & Brew Online Ordering",
    overview: "Your customers can order ahead from their phone and skip the queue.",
    what_we_understand_you_need: ["Fewer people waiting at 8am"],
    what_we_will_build: ["Customers can order and pay in a few taps"],
    what_is_not_included: ["A loyalty stamp card, saved for later"],
    estimated_hours: 120,
    estimated_timeline: "2-3 weeks",
    next_steps_for_approval: ["Reply to confirm the features above"],
  },
};

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, PUT, OPTIONS",
  "Access-Control-Allow-Headers": "*",
};

// Builds a Server-Sent Events body: progress updates, then the result as "done".
// sseBody([{ stage, message }], result) -> "event: progress\ndata: {...}\n\n...event: done\ndata: {...}\n\n"
export function sseBody(progress, result, finalEvent = "done") {
  let body = ": ping\n\n"; // A keep-alive comment, like the real server sends; the client must skip it
  for (const item of progress) body += `event: progress\ndata: ${JSON.stringify(item)}\n\n`;
  body += `event: ${finalEvent}\ndata: ${JSON.stringify(result)}\n\n`;
  return body;
}

export const PLAN_PROGRESS = [
  { stage: "search", message: "Finding similar past projects…" },
  { stage: "research", message: "Estimating hours for 3 features…" },
  { stage: "write", message: "Writing the high-level and detailed scope…" },
  { stage: "save", message: "Checking the hours and saving…" },
];

export const DOCUMENT_PROGRESS = [
  { stage: "internal", message: "Writing the internal spec for the dev team…" },
  { stage: "client", message: "Writing the client document in plain English…" },
  { stage: "jargon", message: "Checking the client copy for jargon…" },
  { stage: "save", message: "Adding the hours and saving…" },
];

// Recalculates hours like the backend's recalculate_hours, so edit tests see real totals.
function recalculated(draft) {
  const features = draft.detailed.features_in_scope.map((feature) => ({
    ...feature,
    total_hrs: feature.frontend_hrs + feature.backend_hrs + feature.ai_or_integration_hrs,
  }));
  const total = features.reduce((sum, feature) => sum + feature.total_hrs, 0);
  return {
    brief_id: BRIEF_ID,
    similar_past_projects: SCOPE.similar_past_projects,
    high_level: { ...draft.high_level, total_effort_hrs: total },
    detailed: { ...draft.detailed, features_in_scope: features },
  };
}

function versionSummary(version, source, scope, note = null) {
  return {
    version,
    source,
    note,
    total_effort_hrs: scope.high_level.total_effort_hrs,
    estimated_timeline: scope.high_level.estimated_timeline,
    feature_count: scope.detailed.features_in_scope.length,
    created_at: "2026-12-16T12:00:00Z",
    is_current: false,
  };
}

// Installs the fake API. `overrides` lets a test replace one endpoint, e.g. to return an error.
// Every request is recorded in the returned `calls` list so tests can check what was sent.
export async function mockApi(page, overrides = {}) {
  const calls = [];
  const history = []; // Fake scope versions, oldest first (like the scope_versions table)

  function addVersion(source, scope, note) {
    history.push({ ...versionSummary(history.length + 1, source, scope, note), scope });
  }
  function versionList() {
    return [...history].reverse().map(({ scope, ...summary }, index) => ({ ...summary, is_current: index === 0 }));
  }

  await page.route(`${API}/**`, async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;

    if (method === "OPTIONS") {
      await route.fulfill({ status: 204, headers: CORS_HEADERS });
      return;
    }

    calls.push({ method, path, body: request.postData(), headers: request.headers() });
    const key = `${method} ${path.replace(BRIEF_ID, ":id")}`;

    let reply;
    if (overrides[key]) reply = overrides[key];
    else if (key === "POST /briefs") reply = { status: 201, json: { brief_id: BRIEF_ID } };
    else if (key === "POST /briefs/:id/extract") reply = { json: NEEDS };
    else if (key === "GET /briefs/:id/questions") reply = { json: QUESTIONS };
    else if (key === "POST /briefs/:id/answers") {
      const sent = JSON.parse(request.postData()).answers;
      const updated = QUESTIONS.map((question) => {
        const match = sent.find((item) => item.question_id === question.id);
        return { ...question, answer: match ? match.answer : null };
      });
      reply = { json: updated };
    } else if (key === "POST /briefs/:id/plan/stream") {
      addVersion("ai", SCOPE);
      reply = { sse: sseBody(PLAN_PROGRESS, SCOPE) };
    } else if (key === "POST /briefs/:id/documents/stream") reply = { sse: sseBody(DOCUMENT_PROGRESS, DOCUMENTS) };
    else if (key === "PUT /briefs/:id/scope") {
      const saved = recalculated(JSON.parse(request.postData()));
      addVersion("edit", saved);
      reply = { json: saved };
    } else if (key === "GET /briefs/:id/scope/versions") reply = { json: versionList() };
    else if (key.startsWith("POST /briefs/:id/scope/versions/")) {
      const number = Number(path.split("/versions/")[1].split("/")[0]);
      const old = history[number - 1];
      addVersion("restore", old.scope, `Restored from v${number}`);
      reply = { json: old.scope };
    } else reply = { status: 404, json: { detail: `No mock for ${key}` } };

    if (reply.sse !== undefined) {
      await route.fulfill({ status: 200, headers: CORS_HEADERS, contentType: "text/event-stream", body: reply.sse });
      return;
    }

    await route.fulfill({
      status: reply.status || 200,
      headers: CORS_HEADERS,
      contentType: "application/json",
      body: JSON.stringify(reply.json),
    });
  });

  return calls;
}
