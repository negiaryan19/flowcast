import { expect, test } from "@playwright/test";

test("real Northline artifacts support replay, SHAP and weather scenarios", async ({
  page,
}) => {
  test.skip(
    process.env.FLOWCAST_VERIFY_NORTHLINE !== "true",
    "Requires local Northline artifacts",
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Northline corridor", exact: true })
    .click();
  const panel = page.getByRole("region", { name: "Northline corridor" });
  await expect(panel.getByText(/Issued:/)).toBeVisible();
  await expect(
    page.getByLabel("Forecast horizon", { exact: true }),
  ).toHaveCount(0);
  for (const horizon of [60, 90, 120, 30]) {
    await page
      .getByLabel("Northline forecast horizon")
      .selectOption(String(horizon));
    await expect(
      panel.getByText(new RegExp(`northline-1-h${horizon}$`)).first(),
    ).toBeVisible();
  }
  await page.getByLabel("Forecast issue time").fill("2025-05-31T20:00");
  await expect(panel.getByText(/Issued: 2025-05-31T20:00/)).toBeVisible();
  await page
    .getByRole("button", { name: "Explain Northline forecast (SHAP)" })
    .click();
  await expect(panel.getByText(/SHAP explains/)).toBeVisible({
    timeout: 30000,
  });
  await panel
    .getByText("Weather scenario for this forecast", { exact: true })
    .click();
  await page.getByLabel("Hourly rainfall mm").fill("5");
  await page.getByRole("button", { name: "Estimate changed weather" }).click();
  await expect(
    panel.getByRole("columnheader", { name: "Simulated", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Check observed model errors" })
    .click();
  await expect(panel.getByText(/matched observations/)).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
});

test("Northline keeps selection context and handles unavailable models", async ({
  page,
}) => {
  await page.route("**/api/v1/northline/summary", (route) =>
    route.fulfill({
      json: {
        segments: [
          { road_id: "NL-001", road_name: "First road" },
          { road_id: "NL-002", road_name: "Second road" },
        ],
        quality: { missing_windows: 4499, duplicates_removed: 1767 },
      },
    }),
  );
  await page.route("**/api/v1/northline/history?**", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/northline/forecast?**", async (route) => {
    const query = new URL(route.request().url()).searchParams;
    const horizon = Number(query.get("horizon"));
    if (horizon === 120) {
      await route.fulfill({
        status: 503,
        json: { detail: "Northline data/models are not prepared locally yet" },
      });
      return;
    }
    await route.fulfill({
      json: {
        identity: {
          road_id: query.get("road_id"),
          horizon_minutes: horizon,
          issue_time: query.get("issue_time") || "2025-05-31T20:00:00",
          target_time: "2025-05-31T21:00:00",
        },
        targets: {
          traffic_volume: {
            forecast: horizon,
            observed: 44,
            units: "vehicles/30 minutes",
            model: "random_forest",
            model_version: `northline-1-h${horizon}`,
            prediction_intervals: { "0.9": [10, 100] },
          },
        },
      },
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Northline corridor", exact: true })
    .click();
  const panel = page.getByRole("region", { name: "Northline corridor" });
  await expect(
    panel.getByText("random_forest · northline-1-h30"),
  ).toBeVisible();
  await page.getByLabel("Northline forecast horizon").selectOption("60");
  await expect(
    panel.getByText("random_forest · northline-1-h60"),
  ).toBeVisible();
  await page.getByLabel("Road segment", { exact: true }).selectOption("NL-002");
  await page.getByLabel("Forecast issue time").fill("2025-05-30T20:00");
  await expect(panel.getByText(/Issued: 2025-05-30T20:00/)).toBeVisible();
  await page.getByLabel("Northline forecast horizon").selectOption("120");
  await expect(panel.getByRole("alert")).toContainText("not prepared");
  await expect(panel.getByText("random_forest · northline-1-h60")).toHaveCount(
    0,
  );
});
