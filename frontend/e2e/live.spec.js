import { expect, test } from "@playwright/test";

// One full run against the REAL backend (uvicorn on 127.0.0.1:8000) — real Groq, Gemini embeddings,
// Pinecone and Postgres. Skipped unless LIVE_API=1 (npm run test:live), because it uses AI quota.
test.skip(!process.env.LIVE_API, "Set LIVE_API=1 to run against the real backend");
test.setTimeout(5 * 60_000);

test("live: sample brief all the way to downloadable PDF", async ({ page, request }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Use a sample brief" }).click();
  await page.getByRole("button", { name: "Analyse brief" }).click();
  await expect(page.getByRole("heading", { name: "What we understood" })).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText(/Stripe/).first()).toBeVisible();

  await page.getByLabel(/measure whether this project is a success/).fill("60 online orders a day within 2 months");
  await page.getByRole("button", { name: "Generate scope" }).click();
  await expect(page.getByRole("heading", { name: "Project scope" })).toBeVisible({ timeout: 180_000 });

  const totalHours = Number(await page.locator(".stat-value").first().textContent());
  expect(totalHours).toBeGreaterThan(0);
  await page.getByRole("tab", { name: "Detailed" }).click();
  await expect(page.getByRole("heading", { name: "Features in scope" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Risks & assumptions" })).toBeVisible();

  await page.getByRole("button", { name: "Create documents" }).click();
  await expect(page.getByText(`About ${totalHours} hours of work`)).toBeVisible({ timeout: 120_000 });

  // The download links really return files
  const pdfUrl = await page.getByRole("link", { name: "Download .pdf" }).getAttribute("href");
  const pdf = await request.get(pdfUrl);
  expect(pdf.ok()).toBe(true);
  expect((await pdf.body()).subarray(0, 4).toString()).toBe("%PDF");

  await page.getByRole("tab", { name: "Internal spec" }).click();
  const mdUrl = await page.getByRole("link", { name: "Download .md" }).getAttribute("href");
  const md = await request.get(mdUrl);
  expect(md.ok()).toBe(true);
  expect(await md.text()).toContain("## Features In Scope");
});
