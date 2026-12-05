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
  await expect(page.getByText(/not (measure )?blood (glucose|sugar)|Not a medical device/i).filter({ visible: true }).first()).toBeVisible();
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
    await expect(page.getByText("Reliable reading").first()).toBeVisible();
    await labInput.fill("70, 40, 20");
    await expect(page.getByText("Can't read this colour").first()).toBeVisible();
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
    await page.getByRole("button", { name: "Read the strip" }).click();
    await expect(page).toHaveURL(/#\/results/);
    await expect(page.getByText(/Rough reading|Reliable reading/).first()).toBeVisible();
    await expect(page.getByText(/not (a |your )?blood (glucose|sugar)/i).filter({ visible: true }).first()).toBeVisible();
    await page.screenshot({ path: shot("results"), fullPage: true, animations: "disabled" });
  });

  test("an off-path colour is not quantified", async ({ page }) => {
    await page.goto("/#/scan");
    await page.locator('input[type="file"]').setInputFiles(fixture("synthetic_offpath.jpg"));
    await page.getByRole("button", { name: "Read the strip" }).click();
    await expect(page.getByText(/Can't read this colour|could not find the coloured square|can't be read/).first()).toBeVisible();
  });

  test("a photo taken before the strip is ready is refused in plain words", async ({ page }) => {
    await page.goto("/#/scan");
    await page.getByRole("button", { name: /Start 3:00 timer/ }).click();
    await page.locator('input[type="file"]').setInputFiles(fixture("synthetic_strip.jpg"));
    await page.getByRole("button", { name: "Read the strip" }).click();
    await expect(page.getByText(/It is too early/)).toBeVisible();
    await expect(page).toHaveURL(/#\/scan/);
  });
});

test("settings buttons keep their own names and damaged saved data does not break the app", async ({ page }) => {
  await page.goto("/#/settings");
  for (const n of ["Normal", "Large", "mg/dL", "mmol/L", "Match my device", "Light", "Dark"]) {
    await expect(page.getByRole("button", { name: n, exact: true })).toHaveCount(1);
  }
  await page.getByRole("button", { name: "Large", exact: true }).click();
  await page.getByText("Text size", { exact: true }).click();
  await expect(page.getByRole("button", { name: "Large", exact: true })).toHaveAttribute("aria-pressed", "true");
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.evaluate(() => { localStorage.setItem("bst.history.v1", '{"bad":1}'); localStorage.setItem("bst.settings.v1", "[]"); });
  await page.goto("/#/history");
  await page.reload();
  await expect(page.getByRole("heading", { name: "My results" })).toBeVisible();
  expect(errors).toEqual([]);
});
