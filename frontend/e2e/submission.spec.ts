import { expect, test } from "@playwright/test";

test("interval metadata follows CQR and legacy residual serving", async ({
  page,
}) => {
  await page.route("**/api/v1/model?**", async (route) => {
    const response = await route.fetch();
    const model = await response.json();
    const cqr =
      new URL(route.request().url()).searchParams.get("horizon") === "1";
    model.interval_calibration = {
      method: cqr ? "cqr" : "residual_conformal",
      levels: {
        "90": {
          level: 0.9,
          test_coverage: cqr ? 91.96 : 94.69,
          mean_width: cqr ? 754.45 : 770.23,
        },
      },
    };
    model.prediction_intervals = {
      "90": { level: 0.9, test_coverage: 94.69, mean_width: 770.23 },
    };
    await route.fulfill({ json: model });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  await expect(page.locator(".interval-meta")).toContainText(
    "CQR · Empirical test coverage: 91.96%",
  );
  await expect(page.locator(".interval-meta")).toContainText("754.45");
  await page.getByLabel("Forecast horizon", { exact: true }).selectOption("3");
  await expect(page.locator(".interval-meta")).toContainText(
    "Residual conformal · Empirical test coverage: 94.69%",
  );
  await expect(page.locator(".interval-meta")).toContainText("770.23");
});

test("Northline family switches invalidate analysis and retain export identity", async ({
  page,
}) => {
  const identity = {
    road_id: "NL-001",
    horizon_minutes: 30,
    issue_time: "2025-05-31T23:00:00",
    target_time: "2025-05-31T23:30:00",
  };
  const context = (sequence: boolean) => ({
    ...identity,
    target: "traffic_volume",
    model_family: sequence ? "sequence" : "classical",
    model: sequence ? "bilstm" : "gradient_boosting",
    model_version: sequence ? "northline-1-h30-seq" : "northline-1-h30",
  });
  await page.route("**/api/v1/northline/summary", (route) =>
    route.fulfill({
      json: {
        segments: [{ road_id: "NL-001", road_name: "First road" }],
        quality: { missing_windows: 0, duplicates_removed: 0 },
      },
    }),
  );
  await page.route("**/api/v1/northline/history?**", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.route("**/api/v1/northline/anomalies?**", (route) =>
    route.fulfill({ json: { events: [] } }),
  );
  await page.route("**/api/v1/northline/forecast?**", (route) => {
    const seq =
      new URL(route.request().url()).searchParams.get("model_family") ===
      "sequence";
    return route.fulfill({
      json: {
        identity,
        analysis_context: context(seq),
        analysis_capabilities: {
          explanation: !seq,
          scenario: !seq,
          monitoring: !seq,
        },
        targets: {
          traffic_volume: {
            ...context(seq),
            forecast: seq ? 133.4105 : 112.8239,
            observed: 125,
            units: "vehicles/30 minutes",
            prediction_intervals: { "0.9": [90, 150] },
          },
        },
      },
    });
  });
  let release: (() => void) | undefined;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  let requested = false;
  await page.route("**/api/v1/northline/explanation?**", async (route) => {
    const params = new URL(route.request().url()).searchParams;
    expect(params.get("model_version")).toBe("northline-1-h30");
    expect(params.get("model_family")).toBe("classical");
    requested = true;
    await pending;
    await route
      .fulfill({
        json: {
          analysis_context: context(false),
          prediction: 112.8239,
          base_value: 100,
          contributions: [{ feature: "speed", contribution: 12.8239 }],
        },
      })
      .catch(() => {});
  });
  await page.goto("/northline");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  const explain = page.getByRole("button", {
    name: "Explain Northline forecast (SHAP)",
  });
  await explain.click();
  await expect.poll(() => requested).toBe(true);
  await page.getByLabel("Volume model family").selectOption("sequence");
  await expect(
    page.getByText(
      /SHAP, weather scenarios and stored error monitoring are unavailable/,
    ),
  ).toBeVisible();
  release!();
  await expect(explain).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Check observed model errors" }),
  ).toBeDisabled();
  await expect(page.getByText(/SHAP explains/)).toHaveCount(0);
  await page
    .getByText("Weather scenario for this forecast", { exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Estimate changed weather" }),
  ).toBeDisabled();
  await page.getByText("Data range and evidence exports").click();
  const download = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Export selected forecast (JSON)" })
    .click();
  const fs = await import("node:fs/promises");
  const payload = JSON.parse(
    await fs.readFile((await (await download).path())!, "utf8"),
  );
  expect(payload.analysis_context).toEqual(context(true));
  await page.getByLabel("Volume model family").selectOption("classical");
  await expect(explain).toBeEnabled();
  await explain.click();
  await expect(page.getByText(/SHAP explains 112.82/)).toBeVisible();
});
