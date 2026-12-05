import { expect, test } from "@playwright/test";
import { existsSync } from "node:fs";

const haveData = existsSync(new URL("../public/generated/registry.json", import.meta.url));
const shot = (name: string) => `e2e/screenshots/${test.info().project.name}-${name}.png`;

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (e) => { throw e; });
});

test("home shows the safety boundary", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText(/not blood glucose|Not a medical device/i).filter({ visible: true }).first()).toBeVisible();
  await page.screenshot({ path: shot("home"), fullPage: true, animations: "disabled" });
});

test("every primary screen renders without errors", async ({ page }) => {
  for (const r of ["scan", "history", "trends", "devices", "settings"]) {
    await page.goto(`/#/${r}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.screenshot({ path: shot(r), fullPage: true, animations: "disabled" });
  }
});

test.describe("research lab", () => {
  test.skip(!haveData, "generated research data not present");

  test("tabs render", async ({ page }) => {
    for (const t of ["overview", "models", "cielab", "dataset", "colour", "calibration", "biofluid", "external", "literature"]) {
      await page.goto(`/#/lab/${t}`);
      await expect(page.getByRole("tab", { selected: true })).toBeVisible();
      await expect(page.locator("[aria-busy=true]")).toHaveCount(0, { timeout: 10_000 });
      await page.screenshot({ path: shot(`lab-${t}`), fullPage: true, animations: "disabled" });
    }
  });

  test("colour lab quantifies a strip colour and refuses an off-path colour", async ({ page }) => {
    await page.goto("/#/lab/colour");
    const labInput = page.getByLabel("L*, a*, b*");
    await labInput.fill("57.29, -19.99, 28.82");
    await expect(page.getByText("Within calibrated range").first()).toBeVisible();
    await labInput.fill("70, 40, 20");
    await expect(page.getByText("Cannot be quantified").first()).toBeVisible();
  });

  test("charts expose a data table", async ({ page }) => {
    await page.goto("/#/lab/models");
    const d = page.locator("details.chart-data").first();
    await d.locator("summary").click();
    await expect(d.locator("tbody tr").first()).toBeVisible();
    expect(await d.locator("tbody tr").count()).toBeGreaterThan(100);
  });

  test("biofluid needs acknowledgement", async ({ page }) => {
    await page.goto("/#/lab/biofluid");
    await expect(page.getByText("Conversion strategy simulation")).toHaveCount(0);
    await page.getByLabel(/I understand this is research material/).click();
    await expect(page.getByText("Conversion strategy simulation")).toBeVisible();
  });
});

test("works offline after the first visit", async ({ page, context }) => {
  test.skip(test.info().project.name !== "desktop", "run once");
  await page.goto("/");
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.reload(); // now controlled by the service worker, assets cached
  await page.goto("/#/lab/overview");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForTimeout(500);
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText(/not a medical device/i).filter({ visible: true }).first()).toBeVisible();
  if (haveData) await expect(page.getByText("Original baseline, reproduced")).toBeVisible(); // cached research data
  await context.setOffline(false);
});

test.describe("scan flow (synthetic photo)", () => {
  test.skip(!haveData, "generated research data not present");
  const fixture = (n: string) => new URL(`./fixtures/${n}`, import.meta.url).pathname;

  test("upload, analyse on device, see an uncalibrated result that is not blood glucose", async ({ page }) => {
    await page.goto("/#/scan");
    await page.locator('input[type="file"]').setInputFiles(fixture("synthetic_strip.jpg"));
    await page.getByRole("button", { name: "Analyse on device" }).click();
    await expect(page).toHaveURL(/#\/results/);
    await expect(page.getByText(/Uncalibrated estimate|Low confidence|Within calibrated range/).first()).toBeVisible();
    await expect(page.getByText(/not (a )?blood glucose/i).filter({ visible: true }).first()).toBeVisible();
    await page.screenshot({ path: shot("results"), fullPage: true, animations: "disabled" });
  });

  test("an off-path colour is not quantified", async ({ page }) => {
    await page.goto("/#/scan");
    await page.locator('input[type="file"]').setInputFiles(fixture("synthetic_offpath.jpg"));
    await page.getByRole("button", { name: "Analyse on device" }).click();
    await expect(page.getByText(/Cannot be quantified|No reacted pad|Rejected/).first()).toBeVisible();
  });
});
