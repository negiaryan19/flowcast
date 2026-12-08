import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const views = [
  "Overview",
  "Forecast history",
  "Model lab",
  "AI Copilot",
  "System health",
  "Settings",
] as const;

test("primary workspace views have no serious accessibility violations", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  await expect(page.getByLabel("Historical replay position")).toBeVisible();

  for (const name of views) {
    await page
      .getByRole("navigation", { name: "Main navigation" })
      .getByRole("button", { name, exact: true })
      .click();
    await expect(page.locator("#main-content h1")).toBeVisible();
    const result = await new AxeBuilder({ page })
      .include("#main-content")
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    const serious = result.violations.filter((item) =>
      ["serious", "critical"].includes(item.impact ?? ""),
    );
    expect(serious, `${name}: ${JSON.stringify(serious, null, 2)}`).toEqual([]);
  }
});

test("login is keyboard reachable and has no serious accessibility violations", async ({
  page,
}) => {
  await page.context().clearCookies();
  await page.route("**/api/v1/auth/me", (route) =>
    route.fulfill({ status: 200, json: { user: null } }),
  );
  await page.goto("/");
  await page.getByRole("tab", { name: "Sign in", exact: true }).click();
  await expect(page.getByLabel("Email address")).toBeFocused();
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  const serious = result.violations.filter((item) =>
    ["serious", "critical"].includes(item.impact ?? ""),
  );
  expect(serious, JSON.stringify(serious, null, 2)).toEqual([]);
});
