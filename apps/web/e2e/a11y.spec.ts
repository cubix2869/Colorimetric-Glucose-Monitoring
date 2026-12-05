import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// Automated accessibility check (WCAG 2.1 A/AA rules that axe can detect).
const ROUTES = ["", "#/scan", "#/history", "#/trends", "#/devices", "#/settings", "#/lab/overview", "#/lab/models", "#/lab/dataset", "#/lab/colour", "#/lab/biofluid", "#/lab/external", "#/lab/literature"];

test.describe("accessibility", () => {
  test.beforeEach(() => { test.skip(test.info().project.name !== "desktop", "run once"); });
  for (const [r, scheme] of [...ROUTES.map((r) => [r, "light"] as const), ...ROUTES.map((r) => [r, "dark"] as const)]) {
    test(`axe (${scheme}): /${r || "home"}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.goto(`/${r}`);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.waitForTimeout(300);
      const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      const summary = res.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.length} × ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
      expect(summary, summary.join("\n")).toEqual([]);
    });
  }
});
