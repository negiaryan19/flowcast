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

test("Northline shows local-reproduction guidance cleanly when summary returns 503", async ({
  page,
}) => {
  let summaryCalls = 0;
  let extraCalls = 0;
  let allowSummary = false;
  await page.route("**/api/v1/northline/summary", (route) => {
    summaryCalls += 1;
    if (!allowSummary) {
      return route.fulfill({
        status: 503,
        json: { detail: "Northline data/models are not prepared locally yet" },
      });
    }
    return route.fulfill({
      json: {
        segments: [{ road_id: "NL-001", road_name: "First road" }],
        quality: { missing_windows: 0, duplicates_removed: 0 },
      },
    });
  });
  await page.route("**/api/v1/northline/history?**", (route) => {
    extraCalls += 1;
    return route.fulfill({ json: [] });
  });
  await page.route("**/api/v1/northline/forecast?**", (route) => {
    extraCalls += 1;
    return route.fulfill({
      json: {
        identity: {
          road_id: "NL-001",
          horizon_minutes: 30,
          issue_time: "2025-05-20T08:00:00",
          target_time: "2025-05-20T08:30:00",
        },
        targets: {
          traffic_volume: {
            forecast: 120,
            observed: 118,
            units: "vehicles/30 minutes",
            model: "xgboost",
            model_version: "northline-1-h30",
            prediction_intervals: { "0.9": [90, 150] },
          },
        },
      },
    });
  });
  await page.goto("/northline");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  const panel = page.getByRole("region", { name: "Northline corridor" });
  await expect(panel.getByRole("alert")).toContainText(
    "reproduce_northline.py",
  );
  expect(summaryCalls).toBe(1);
  expect(extraCalls).toBe(0);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await page.setViewportSize({ width: 1440, height: 900 });
  allowSummary = true;
  await panel.getByRole("button", { name: "Retry availability" }).click();
  await expect(
    panel.getByRole("cell", { name: "xgboost · northline-1-h30", exact: true }),
  ).toBeVisible();
  await panel
    .getByText("Recent recorded observations (latest 48 windows)", {
      exact: true,
    })
    .click();
  await expect(
    panel.getByText("No recorded observations available for this segment."),
  ).toBeVisible();
  for (const [width, height] of [
    [390, 844],
    [768, 1024],
    [1440, 900],
  ]) {
    await page.setViewportSize({ width, height });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
  }
});

test("Northline analytics, confidence, weather and exports stay in replay context", async ({
  page,
}) => {
  await page.route("**/api/v1/northline/summary", (route) =>
    route.fulfill({
      json: {
        segments: [
          { road_id: "NL-001", road_name: "First road" },
          { road_id: "NL-002", road_name: "Second road" },
        ],
        quality: { missing_windows: 12, duplicates_removed: 3 },
      },
    }),
  );
  await page.route("**/api/v1/northline/history?**", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/northline/forecast?**", (route) => {
    const query = new URL(route.request().url()).searchParams;
    const horizon = Number(query.get("horizon"));
    return route.fulfill({
      json: {
        identity: {
          road_id: query.get("road_id"),
          horizon_minutes: horizon,
          issue_time: "2025-05-20T08:00:00",
          target_time: "2025-05-20T08:30:00",
        },
        targets: {
          traffic_volume: {
            forecast: 120,
            observed: 118,
            units: "vehicles/30 minutes",
            model: "random_forest",
            model_version: `northline-1-h${horizon}`,
            prediction_intervals: { "0.9": [90, 150] },
          },
        },
      },
    });
  });
  await page.route("**/api/v1/northline/heatmap?**", (route) =>
    route.fulfill({
      json: {
        start: "2025-05-20T00:00:00",
        end: "2025-05-20T23:59:59",
        rows: [
          {
            road_id: "NL-001",
            timestamp: "2025-05-20T08:00:00",
            congestion_level: "Moderate",
            observed_window: true,
            traffic_volume: 118,
            avg_speed: 42,
          },
        ],
      },
    }),
  );
  await page.route("**/api/v1/northline/comparison?**", (route) =>
    route.fulfill({
      json: {
        rows: [
          {
            road_id: "NL-001",
            road_name: "First road",
            mean_volume: 118,
            mean_speed: 42,
            mean_travel_minutes: 3.2,
            incident_windows: 1,
            recorded_windows: 48,
          },
        ],
      },
    }),
  );
  await page.route("**/api/v1/northline/evaluation?**", (route) =>
    route.fulfill({
      json: {
        horizon_minutes: 30,
        version: "northline-1-h30",
        targets: {
          traffic_volume: {
            champion: "random_forest",
            candidates: {
              random_forest: {
                test: {
                  sample_count: 15476,
                  mae: 43.1,
                  rmse: 59.2,
                  wape: 9.3,
                },
              },
            },
            intervals: {
              "0.9": {
                coverage: 0.892,
                mean_width: 185.2,
                calibration_count: 15386,
              },
            },
          },
        },
      },
    }),
  );
  await page.route("**/api/v1/northline/sequences?**", (route) =>
    route.fulfill({
      json: {
        classical_champion: "random_forest",
        classical_test_rmse: 59.2,
        rows: [
          {
            model: "lstm",
            length: 24,
            validation_rmse: 61,
            test_rmse: 65.5,
            test_mae: 46.7,
            test_samples: 15476,
            beats_classical: false,
          },
        ],
      },
    }),
  );
  await page.route("**/api/v1/northline/weather-analysis?**", (route) =>
    route.fulfill({
      json: {
        interpretation:
          "descriptive association from recorded historical windows; not causal",
        rows: [
          {
            weather_condition: "rain",
            mean_volume: 110,
            mean_speed: 38,
            mean_travel_minutes: 3.8,
            mean_rainfall: 4.2,
            recorded_windows: 30,
          },
        ],
      },
    }),
  );
  await page.route("**/api/v1/northline/export.csv?**", (route) =>
    route.fulfill({
      body: "road_id,traffic_volume\nNL-001,118\n",
      headers: {
        "content-type": "text/csv",
        "content-disposition":
          'attachment; filename="northline-observations.csv"',
      },
    }),
  );

  await page.goto("/");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Northline corridor", exact: true })
    .click();
  const panel = page.getByRole("region", { name: "Northline corridor" });
  await panel.getByRole("tab", { name: "Congestion heatmap" }).click();
  await expect(panel.getByText("Recorded congestion heatmap")).toBeVisible();
  await panel.getByRole("tab", { name: "Road comparison" }).click();
  await expect(panel.getByText("Recorded road comparison")).toBeVisible();
  await panel.getByRole("tab", { name: "Model performance" }).click();
  await expect(panel.getByText("Champion model scoreboard")).toBeVisible();
  await expect(panel.getByText("Not promoted")).toBeVisible();
  await panel.getByRole("tab", { name: "Prediction confidence" }).click();
  await expect(
    panel.getByText("Held-out prediction interval calibration"),
  ).toBeVisible();
  await expect(panel.getByText("89.2%", { exact: true })).toBeVisible();
  await panel.getByRole("tab", { name: "Weather patterns" }).click();
  await expect(panel.getByText("Weather and recorded traffic")).toBeVisible();
  await expect(panel.getByText(/not causal/)).toBeVisible();

  await panel.getByText("Data range and evidence exports").click();
  await expect(page.getByLabel("Northline range start")).toHaveValue(
    "2025-05-20",
  );
  const csvDownload = page.waitForEvent("download");
  await panel
    .getByRole("button", { name: "Export selected observations (CSV)" })
    .click();
  expect((await csvDownload).suggestedFilename()).toBe(
    "northline-observations.csv",
  );
  const jsonDownload = page.waitForEvent("download");
  await panel
    .getByRole("button", { name: "Export selected forecast (JSON)" })
    .click();
  expect((await jsonDownload).suggestedFilename()).toBe(
    "northline-selected-forecast.json",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
});
