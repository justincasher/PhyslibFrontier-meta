import { expect, test } from "@playwright/test";

// The whole site in a browser, on made-up answers from the server.
const question = {
  id: "ice", title: "Why does ice float?", url: "https://core.test/ice", history_url: "https://core.test/log", status: "ongoing",
  text: "# Why does ice float?\n\nDensity <img src=x onerror=alert(1)> $\\rho$.", scratchpad: null,
  evidence: { "Basic.md": true }, files: { "Basic.md": "It is **less dense**." },
};
const answers = {
  activity: { changes: [], submissions: [] }, questions: { questions: [question] }, directions: { directions: [] }, papers: { papers: [] },
  votes: { votes: {}, mine: {}, folders: {} }, comments: { comments: [] }, "questions/ice": question,
  "submissions/mine": { submissions: [] }, "reviewer-keys/mine": { keys: [] },
  "reviewer-keys/setup": { servers: [], max_keys: 5, max_daily: 50, consent: {}, consent_version: 1 },
};

async function open(page, hash, user = null) {
  const posts = [];
  await page.route("**/api/**", (route) => {
    const name = new URL(route.request().url()).pathname.slice("/api/".length);
    if (route.request().method() === "POST") {
      posts.push([name, route.request().postDataJSON()]);
      return route.fulfill({ json: {} });
    }
    const answer = name === "state" ? { user, sign_in: true, submissions_open: true } : answers[name];
    return answer ? route.fulfill({ json: answer }) : route.fulfill({ status: 404, json: { error: "Not found." } });
  });
  await page.goto(`/#${hash}`);
  return posts;
}

test("a menu opens on pointing at its tab, and goes to a page", async ({ page }) => {
  await open(page, "home");
  await page.locator("summary", { hasText: "About" }).hover();
  await page.getByRole("link", { name: "Overview" }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
  await expect(page.locator(".nav-menu[open]")).toHaveCount(0);
});

test("the phone menu goes to a page", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await open(page, "home");
  await page.getByRole("button", { name: "Open the menu" }).click();
  await page.locator("#phone-nav").getByRole("link", { name: "Workflow" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Workflow" })).toBeVisible();
  await expect(page.locator("#phone-nav")).toHaveCount(0);
});

test("signing in comes back to the page it was asked for on", async ({ page }) => {
  await open(page, "question/ice");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("link", { name: "Continue to GitHub" })).toHaveAttribute("href", "/auth/github/start?return=%23question%2Fice");
});

test("a goal's page shows its evidence, and its text never as HTML", async ({ page }) => {
  await open(page, "question/ice");
  await expect(page.locator(".evidence-md strong")).toHaveText("less dense");
  await expect(page.locator(".goal-question")).toContainText("<img src=x onerror=alert(1)>");
  await expect(page.locator("main img")).toHaveCount(0);
  await expect(page.locator(".goal-question .katex")).toBeVisible();
});

test("proposing a goal", async ({ page }) => {
  const posts = await open(page, "submit", { login: "ada", maintainer: false });
  await expect(page.getByLabel("Title")).toBeFocused();
  await page.getByLabel("Title").fill("Why is the sky blue?");
  await page.getByText("electromagnetism").click();
  await page.getByLabel("Proposal").fill("Scattering.");
  await page.getByRole("button", { name: "Post proposal" }).click();
  await expect(page.getByRole("status").first()).toHaveText("Thank you. Your submission is waiting for a maintainer.");
  await expect(page).toHaveURL(/#mine$/);
  expect(posts).toEqual([["submissions", { kind: "question", title: "Why is the sky blue?", text: "Scattering.\n\nPhyslib folder: electromagnetism" }]]);
});

test("light and dark are remembered", async ({ page }) => {
  await open(page, "home");
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("choosing what runs the writer, with the pointer and the keyboard", async ({ page }) => {
  await open(page, "home");
  const picker = page.getByRole("button", { name: /What runs the writer/ });
  await picker.click();
  await page.getByRole("option", { name: "ChatGPT subscription" }).click();
  await expect(page.getByText("physlib-frontier work --agent codex --loop")).toBeVisible();
  await expect(picker).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("End");
  await page.waitForTimeout(250);   // the pointer still rests on the list, and must not take the choice back
  await page.keyboard.press("Enter");
  await expect(page.getByText("physlib-frontier work --agent api --loop")).toBeVisible();
  await picker.click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await picker.click();
  await page.getByRole("heading", { level: 1 }).click();
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await page.reload();
  await expect(picker).toHaveText("Anthropic API key");
});

test("the workflow's stages, a page at a time", async ({ page }) => {
  const now = Date.now() / 1000;
  const changes = Array.from({ length: 25 }, (_, index) => ({
    number: 100 + index, subject: `Change ${index}`, url: "https://core.test/c", status: "merged", task: "bump", author: "Ada",
    created: now - index * 60, updated: now - index * 60, events: [{ at: now, kind: "merged", text: "Merged by the reviewer" }],
  }));
  await open(page, "workflow");
  await page.route("**/api/activity", (route) => route.fulfill({ json: { changes, submissions: [] } }));
  await page.reload();
  await expect(page.getByRole("link", { name: "Why does ice float?" })).toBeVisible();
  await page.getByRole("button", { name: /Merged this week/ }).click();
  await expect(page.getByText("1–10 of 25")).toBeVisible();
  await page.getByRole("button", { name: "Page 3" }).click();
  await expect(page.getByText("21–25 of 25")).toBeVisible();
  await expect(page.getByRole("button", { name: "Next page" })).toBeDisabled();
  await page.getByRole("button", { name: "Log of change 124" }).click();
  await expect(page.getByText("Merged by the reviewer")).toBeVisible();
});

test("the pages of About, and an old link to a handbook's page", async ({ page }) => {
  const text = "# Naming things\n\nUse good names.";
  answers.reviewing = { available: true, physlib_exclude: [], prompts: [],
    handbooks: [{ name: "Code", used_for: "every change", pages: [{ name: "Naming.md", source: "physlib", text, url: "https://g.test/a", edit_url: "https://g.test/b" }, { name: "Proofs.md", source: "physlib", text: "# Proofs\n\nKeep them short.", url: "https://g.test/a", edit_url: "https://g.test/b" }] }],
    ci: [{ name: "10-copyright", checks: "Every file has a header. Nothing else.", url: "https://g.test/c", origin: "New" }] };
  await open(page, "reviewing/Code%3ANaming.md");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Naming things");
  await page.getByRole("link", { name: "Next → Proofs" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Proofs");
  await page.getByRole("link", { name: "← Handbooks" }).click();
  await expect(page.getByRole("link", { name: /^Naming Use full names/ })).toBeVisible();
  await page.locator("main").getByRole("link", { name: "How review works" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("How review works");
  await page.getByRole("link", { name: /Technical details/ }).click();
  await expect(page.getByText("Nothing else.")).toBeHidden();
  await page.getByText("10-copyright").click();
  await expect(page.getByText("Nothing else.")).toBeVisible();
});
