import { expect, test } from "@playwright/test";
import { BRIEF_ID, PLAN_PROGRESS, SCOPE, mockApi, sseBody } from "./mock-api.js";

// Fills step 1 with the built-in sample brief and runs extraction.
async function analyseSampleBrief(page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Use a sample brief" }).click();
  await page.getByRole("button", { name: "Analyse brief" }).click();
  await expect(page.getByRole("heading", { name: "What we understood" })).toBeVisible();
}

test("full workflow: brief -> questions -> scope (both views) -> documents", async ({ page }) => {
  const calls = await mockApi(page);
  await analyseSampleBrief(page);

  // Step 2 shows the extracted needs and the clarifying questions
  await expect(page.getByText("Card payments via Stripe")).toBeVisible();
  await expect(page.getByText("around $12,000")).toBeVisible();
  await expect(page.getByText("Not mentioned")).toBeVisible(); // deadline was null
  await page.getByLabel("Is there a date you need this live by?").fill("Before April 1st");
  await page.getByRole("button", { name: "Generate scope" }).click();

  // Step 3: high-level view first
  await expect(page.getByRole("heading", { name: "Project scope" })).toBeVisible();
  await expect(page.getByText("hours total")).toBeVisible();
  await expect(page.locator(".stat-value").first()).toHaveText("120");
  // Past-project names are private: the API returns them, but the UI must never show them
  await expect(page.getByText("Crumb & Co - Bakery Ordering")).toHaveCount(0);

  // Toggle to the detailed view: feature table with the hour split
  await page.getByRole("tab", { name: "Detailed" }).click();
  const featureRow = page.getByRole("row", { name: /Card payments/ });
  await expect(featureRow).toContainText("40");
  await expect(page.getByText("Loyalty stamp card (later phase)")).toBeVisible();
  await page.getByRole("tab", { name: "High-level" }).click();
  await expect(page.getByRole("heading", { name: "What we deliver" })).toBeVisible();

  // Step 4: documents with download links
  await page.getByRole("button", { name: "Create documents" }).click();
  await expect(page.getByRole("heading", { name: "Bloom & Brew Online Ordering" })).toBeVisible();
  await expect(page.getByText("About 120 hours of work, delivered over 2-3 weeks.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Download .pdf" })).toHaveAttribute(
    "href",
    `http://127.0.0.1:8000/briefs/${BRIEF_ID}/documents/client?format=pdf`
  );

  await page.getByRole("tab", { name: "Internal spec" }).click();
  await expect(page.getByText(/React and FastAPI/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Download .md" })).toHaveAttribute(
    "href",
    `http://127.0.0.1:8000/briefs/${BRIEF_ID}/documents/internal?format=md`
  );

  // The API was called in the right order (the history list loads alongside, so it's checked separately)
  const paths = calls.map((call) => `${call.method} ${call.path.replace(BRIEF_ID, ":id")}`);
  expect(paths.filter((path) => !path.endsWith("/scope/versions"))).toEqual([
    "POST /briefs",
    "POST /briefs/:id/extract",
    "GET /briefs/:id/questions",
    "POST /briefs/:id/answers",
    "POST /briefs/:id/plan/stream",
    "POST /briefs/:id/documents/stream",
  ]);
  expect(paths).toContain("GET /briefs/:id/scope/versions");
});

test("only answered questions are sent, and blank answers skip the /answers call", async ({ page }) => {
  const calls = await mockApi(page);
  await analyseSampleBrief(page);
  await page.getByLabel("How will you measure success?").fill("  50 online orders a day  ");
  await page.getByRole("button", { name: "Generate scope" }).click();
  await expect(page.getByRole("heading", { name: "Project scope" })).toBeVisible();

  const answersCall = calls.find((call) => call.path.endsWith("/answers"));
  expect(JSON.parse(answersCall.body)).toEqual({
    answers: [{ question_id: "success_metrics", answer: "50 online orders a day" }],
  });

  // Second run: no answers at all -> straight to /plan
  const secondCalls = await mockApi(page);
  await page.getByRole("button", { name: "New brief" }).click();
  await analyseSampleBrief(page);
  await page.getByRole("button", { name: "Generate scope" }).click();
  await expect(page.getByRole("heading", { name: "Project scope" })).toBeVisible();
  expect(secondCalls.some((call) => call.path.endsWith("/answers"))).toBe(false);
});

test("API errors are shown and the user can retry", async ({ page }) => {
  await mockApi(page, {
    "POST /briefs/:id/extract": { status: 502, json: { detail: "AI extraction failed, please try again" } },
  });
  await page.goto("/");
  await page.getByLabel("Brief text").fill("We need a booking app.");
  await page.getByRole("button", { name: "Analyse brief" }).click();

  await expect(page.getByRole("alert")).toContainText("AI extraction failed, please try again");
  await expect(page.getByRole("heading", { name: "Start with the client's brief" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Analyse brief" })).toBeEnabled();
});

test("422 validation errors are turned into readable text", async ({ page }) => {
  await mockApi(page, {
    "POST /briefs": { status: 422, json: { detail: [{ msg: "Field required" }, { msg: "Value error" }] } },
  });
  await page.goto("/");
  await page.getByLabel("Brief text").fill("x");
  await page.getByRole("button", { name: "Analyse brief" }).click();
  await expect(page.getByRole("alert")).toContainText("Field required; Value error");
});

test("backend offline shows a clear message", async ({ page }) => {
  await page.route("http://127.0.0.1:8000/**", (route) => route.abort("connectionrefused"));
  await page.goto("/");
  await page.getByLabel("Brief text").fill("We need a booking app.");
  await page.getByRole("button", { name: "Analyse brief" }).click();
  await expect(page.getByRole("alert")).toContainText("Cannot reach the ScopeAI API");
});

test("PDF upload sends the file as multipart form data", async ({ page }) => {
  const calls = await mockApi(page);
  await page.goto("/");
  await page.getByRole("tab", { name: "Upload PDF" }).click();
  await expect(page.getByRole("button", { name: "Analyse brief" })).toBeDisabled();

  await page.getByLabel("PDF brief").setInputFiles({
    name: "client-brief.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4 fake pdf for the test"),
  });
  await expect(page.getByText("Selected: client-brief.pdf")).toBeVisible();
  await page.getByRole("button", { name: "Analyse brief" }).click();
  await expect(page.getByRole("heading", { name: "What we understood" })).toBeVisible();

  const createCall = calls.find((call) => call.method === "POST" && call.path === "/briefs");
  expect(createCall.headers["content-type"]).toContain("multipart/form-data");
  expect(createCall.body).toContain('filename="client-brief.pdf"');
  expect(createCall.body).not.toContain('name="text"');
});

test("stepper: locked steps are disabled, finished steps can be revisited", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Analyse brief" })).toBeDisabled(); // empty brief
  await expect(page.getByRole("button", { name: /Scope/ })).toBeDisabled();

  await page.getByRole("button", { name: "Use a sample brief" }).click();
  await page.getByRole("button", { name: "Analyse brief" }).click();
  await page.getByLabel("How will you measure success?").fill("50 orders a day");
  await page.getByRole("button", { name: "Generate scope" }).click();
  await expect(page.getByRole("heading", { name: "Project scope" })).toBeVisible();

  // Go back to Questions: the typed answer is still there
  await page.getByRole("button", { name: /Questions/ }).click();
  await expect(page.getByLabel("How will you measure success?")).toHaveValue("50 orders a day");
  // Forward again to Scope without re-running anything
  await page.getByRole("button", { name: /Scope/ }).click();
  await expect(page.getByRole("heading", { name: "Project scope" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Documents/ })).toBeDisabled();
});

test("loading banner shows while the AI works", async ({ page }) => {
  await mockApi(page);
  // Slow down /plan/stream so the banner is visible
  await page.route("http://127.0.0.1:8000/briefs/*/plan/stream", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.fallback();
  });
  await analyseSampleBrief(page);
  await page.getByRole("button", { name: "Generate scope" }).click();
  await expect(page.getByRole("status")).toContainText("Finding similar past projects");
  await expect(page.getByRole("button", { name: "Generate scope" })).toBeDisabled();
  await expect(page.getByRole("heading", { name: "Project scope" })).toBeVisible();
  await expect(page.getByRole("status")).toHaveCount(0);
});

test("live progress: streamed errors show the banner, and the user can retry", async ({ page }) => {
  await mockApi(page, {
    "POST /briefs/:id/plan/stream": {
      sse: sseBody(PLAN_PROGRESS.slice(0, 2), { status: 429, detail: "Today's free AI quota is used up." }, "error"),
    },
  });
  await analyseSampleBrief(page);
  await page.getByRole("button", { name: "Generate scope" }).click();

  await expect(page.getByRole("alert")).toContainText("Today's free AI quota is used up.");
  await expect(page.getByRole("button", { name: "Generate scope" })).toBeEnabled();
  await expect(page.getByRole("heading", { name: "Project scope" })).toHaveCount(0);
});

test("edit scope: hours are recalculated, a version is saved, and old documents are cleared", async ({ page }) => {
  const calls = await mockApi(page);
  await analyseSampleBrief(page);
  await page.getByRole("button", { name: "Generate scope" }).click();
  await page.getByRole("button", { name: "Create documents" }).click();
  await expect(page.getByRole("heading", { name: "Bloom & Brew Online Ordering" })).toBeVisible();

  // Back to the scope and edit it
  await page.getByRole("button", { name: /Scope/ }).click();
  await page.getByRole("button", { name: "Edit scope" }).click();
  await expect(page.getByRole("heading", { name: "Edit scope" })).toBeVisible();

  await page.getByLabel("Feature 1 Frontend hours").fill("40"); // 30 -> 40
  await page.getByLabel("Remove feature 3").click(); // Drop "Staff order screen" (30 hrs)
  await page.getByRole("button", { name: "+ Add feature" }).click();
  await page.getByLabel("Feature 3 name").fill("Ready notifications");
  await page.getByLabel("Feature 3 Backend hours").fill("12");
  await page.getByLabel("Overall timeline").fill("3 weeks");
  await expect(page.getByText("New total:")).toContainText("112 hrs"); // 60 + 40 + 12, live
  await page.getByRole("button", { name: "Save changes" }).click();

  // Saved: back to the read-only view with the new numbers
  await expect(page.getByRole("heading", { name: "Project scope" })).toBeVisible();
  await expect(page.locator(".stat-value").first()).toHaveText("112");
  await expect(page.locator(".stat-value").nth(1)).toHaveText("3 weeks");
  await expect(page.getByRole("button", { name: /Documents/ })).toBeDisabled(); // Old documents cleared

  const putCall = calls.find((call) => call.method === "PUT");
  const sent = JSON.parse(putCall.body);
  expect(sent.detailed.features_in_scope.map((feature) => feature.feature_name)).toEqual([
    "Online ordering",
    "Card payments",
    "Ready notifications",
  ]);
  expect(sent.detailed.features_in_scope[0].frontend_hrs).toBe(40);
  expect(sent.high_level.estimated_timeline).toBe("3 weeks");
  expect(sent.detailed.features_out_of_scope).toEqual(SCOPE.detailed.features_out_of_scope);

  // History: v2 (edited) is current; restoring v1 brings the AI's 120 hrs back as v3
  await page.getByText(/History · 2 versions/).click();
  await page.getByRole("button", { name: "Restore version 1" }).click();
  await expect(page.locator(".stat-value").first()).toHaveText("120");
  await expect(page.getByText(/History · 3 versions/)).toBeVisible();
  await expect(page.getByText("Restored from v1")).toBeVisible();
});

test("edit scope: cancel throws the changes away", async ({ page }) => {
  const calls = await mockApi(page);
  await analyseSampleBrief(page);
  await page.getByRole("button", { name: "Generate scope" }).click();
  await page.getByRole("button", { name: "Edit scope" }).click();
  await page.getByLabel("Feature 1 Frontend hours").fill("999");
  await page.getByRole("button", { name: "Cancel" }).click();

  await expect(page.locator(".stat-value").first()).toHaveText("120");
  expect(calls.some((call) => call.method === "PUT")).toBe(false);
});

test("documents can be regenerated from the documents step", async ({ page }) => {
  const calls = await mockApi(page);
  await analyseSampleBrief(page);
  await page.getByRole("button", { name: "Generate scope" }).click();
  await page.getByRole("button", { name: "Create documents" }).click();
  await expect(page.getByRole("heading", { name: "Bloom & Brew Online Ordering" })).toBeVisible();

  await page.getByRole("button", { name: "Regenerate" }).click();
  await expect(page.getByRole("heading", { name: "Bloom & Brew Online Ordering" })).toBeVisible();
  expect(calls.filter((call) => call.path.endsWith("/documents/stream"))).toHaveLength(2);
});
