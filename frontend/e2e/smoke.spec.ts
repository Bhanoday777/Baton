import { expect, test as base, type Page } from "@playwright/test";

// Every test also fails on any console error or uncaught exception.
const test = base.extend<{ noConsoleErrors: void }>({
  noConsoleErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
      page.on("pageerror", (e) => errors.push(e.message));
      await use();
      expect(errors, "console errors").toEqual([]);
    },
    { auto: true },
  ],
});

const seconds = async (page: Page) => {
  const [h, m, s] = (await page.getByTestId("sim-clock").innerText()).split(":").map(Number);
  return h * 3600 + m * 60 + s;
};

/** Start a real greedy run (the fastest strategy) and wait until it can be played. */
async function loadRun(page: Page) {
  await page.goto("/#/live");
  await page.getByLabel("Strategy").selectOption("greedy");
  await page.getByRole("button", { name: "Run simulation" }).click();
  await expect(page.getByRole("button", { name: "Play", exact: true })).toBeEnabled({ timeout: 120_000 });
}

test("Live loads with its map, panels and data labels", async ({ page }) => {
  await page.goto("/#/live");
  await expect(page.getByText("Baton", { exact: true })).toBeVisible();
  await expect(page.getByText("Simulating", { exact: true })).toBeVisible();
  await expect(page.getByTestId("map").locator("canvas").first()).toBeVisible();
  await expect(page.getByLabel("Scenario").locator("option")).toHaveCount(6); // from /api/scenarios
  await expect(page.getByRole("complementary", { name: "Dispatch feed" })).toBeVisible();
  await expect(page.getByText(/traffic is SIMULATED/i)).toBeVisible();
  // no run yet: nothing to play, and no invented numbers
  await expect(page.getByRole("button", { name: "Play", exact: true })).toBeDisabled();
  await expect(page.getByTestId("kpi-on-time")).toHaveText("–");
});

test("Play advances the clock, and Pause stops it", async ({ page }) => {
  await loadRun(page);
  await expect(page.getByTestId("sim-clock")).toHaveText("08:00:00");
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect.poll(() => seconds(page)).toBeGreaterThan(8 * 3600 + 5);
  await page.getByRole("button", { name: "Pause" }).click();
  const stopped = await seconds(page);
  await page.waitForTimeout(700);
  expect(await seconds(page)).toBe(stopped);
});

test("Speed buttons change how fast time passes", async ({ page }) => {
  await loadRun(page);
  const gained = async (speed: string) => {
    await page.getByRole("button", { name: speed, exact: true }).click();
    await expect(page.getByRole("button", { name: speed, exact: true })).toHaveAttribute("aria-pressed", "true");
    await page.getByRole("button", { name: "Play", exact: true }).click();
    const from = await seconds(page);
    await page.waitForTimeout(2000);
    await page.getByRole("button", { name: "Pause" }).click();
    return (await seconds(page)) - from;
  };
  const slow = await gained("1×");
  const fast = await gained("60×");
  expect(fast).toBeGreaterThan(Math.max(slow, 1) * 10);
});

test("Scrubbing fills the KPIs and feed; a feed row opens details", async ({ page }) => {
  await loadRun(page);
  await page.getByLabel("Timeline").fill(String(19 * 3600));
  await expect(page.getByTestId("sim-clock")).toHaveText("19:00:00");
  await expect(page.getByTestId("kpi-on-time")).toHaveText(/\d+\.\d%/);
  const feed = page.getByRole("complementary", { name: "Dispatch feed" });
  await feed.getByRole("button").filter({ hasText: "to rider" }).first().click();
  const card = page.getByTestId("detail-card");
  await expect(card).toContainText("Promised by");
  await card.getByRole("button", { name: /Show rider/ }).click();
  await card.getByRole("button", { name: "Follow rider" }).click();
  await expect(card.getByRole("button", { name: "Stop following" })).toBeVisible();
  await card.getByRole("button", { name: "Close details" }).click();
  await expect(card).toBeHidden();
});

test("Compare shows two synchronized maps and a results table", async ({ page }) => {
  await page.goto("/#/compare");
  await page.getByRole("button", { name: "Compare", exact: true }).click(); // greedy + insertion by default
  await expect(page.getByTestId("results-table")).toBeVisible({ timeout: 200_000 });
  await expect(page.getByTestId("map")).toHaveCount(2);
  await expect(page.getByTestId("map").locator("canvas.maplibregl-canvas")).toHaveCount(2);
  await expect(page.getByTestId("results-table")).toContainText("Greedy");
  await expect(page.getByTestId("results-table")).toContainText("Insertion");
  await page.getByLabel("Timeline").fill(String(20 * 3600)); // one clock drives both
  await expect(page.getByTestId("kpi-on-time")).toHaveCount(2);
  for (const kpi of await page.getByTestId("kpi-on-time").all()) await expect(kpi).toHaveText(/\d+\.\d%/);
});

test("Benchmarks shows the numbers served by the API", async ({ page, request }) => {
  const data = await (await request.get("/api/benchmarks")).json();
  const greedy = data.runs.filter((r: { strategy: string }) => r.strategy === "greedy");
  const mean = greedy.reduce((s: number, r: { summary: { on_time_pct: number } }) => s + r.summary.on_time_pct, 0) / greedy.length;
  await page.goto("/#/benchmarks");
  await expect(page.getByTestId("bench-headline")).toContainText(`${mean.toFixed(1)}%`);
});
