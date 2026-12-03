import { expect, test, type Page } from "@playwright/test";
import type { HistoryPoint } from "../src/types";

const apiUrl = "http://127.0.0.1:8765";
const rounded = (n: number) =>
  new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(n);

async function enter(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  await expect(page.getByLabel("Historical replay position")).toBeVisible();
}

test("replay forecast, interval, observation, SHAP and scenario share one context", async ({
  page,
  request,
}) => {
  await enter(page);
  await page.getByLabel("Forecast horizon").selectOption("3");
  await expect(page.getByText("+3 hours forecast horizon")).toBeVisible();
  const history: HistoryPoint[] = await (
    await request.get(`${apiUrl}/api/v1/history?horizon=3&limit=48`)
  ).json();
  const selected = history[0];
  await page.getByLabel("Historical replay position").fill("0");
  await expect(page.locator(".forecast-interval strong").first()).toHaveText(
    `${rounded(selected.prediction_intervals["90"].lower)}–${rounded(selected.prediction_intervals["90"].upper)} veh/h`,
  );
  const responsePromise = page.waitForResponse((r) =>
    r.url().includes("/forecast/explain/shap?"),
  );
  await page.getByRole("button", { name: "Explain this forecast" }).click();
  const explanation = await (await responsePromise).json();
  expect(explanation.target_time).toBe(selected.target_time);
  expect(explanation.issue_time).toBe(selected.issue_time);
  expect(explanation.horizon_hours).toBe(3);
  expect(explanation.predicted_volume).toBeCloseTo(selected.predicted, 0);
  await expect(page.locator(".shap-baseline-row")).toContainText(
    rounded(selected.predicted),
  );
  await page.getByRole("button", { name: "Model lab", exact: true }).click();
  const scenarioPromise = page.waitForResponse(
    (r) =>
      r.url().includes("/scenarios/weather") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Run scenario" }).click();
  const scenario = await (await scenarioPromise).json();
  expect(scenario.context.target_time).toBe(selected.target_time);
  expect(scenario.context.horizon_hours).toBe(3);
  expect(scenario.baseline_prediction).toBe(selected.predicted);
  await expect(page.locator(".scenario-result")).toContainText("vehicles/hour");
});

test("a late explanation cannot overwrite the newly selected replay row", async ({
  page,
  request,
}) => {
  await enter(page);
  const history: HistoryPoint[] = await (
    await request.get(`${apiUrl}/api/v1/history?limit=48`)
  ).json();
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let started!: () => void;
  const startedPromise = new Promise<void>((resolve) => {
    started = resolve;
  });
  await page.route("**/api/v1/forecast/explain/shap?*", async (route) => {
    const response = await route.fetch();
    if (
      new URL(route.request().url()).searchParams.get("target_time") ===
      history[0].target_time
    ) {
      started();
      await held;
    }
    await route.fulfill({ response });
  });
  await page.getByLabel("Historical replay position").fill("0");
  await page.getByRole("button", { name: "Explain this forecast" }).click();
  await startedPromise;
  await page.getByLabel("Historical replay position").fill("1");
  await page.getByRole("button", { name: "Explain this forecast" }).click();
  await expect(page.locator(".shap-baseline-row")).toContainText(
    rounded(history[1].predicted),
  );
  const oldResponse = page.waitForResponse(
    (r) =>
      new URL(r.url()).searchParams.get("target_time") ===
        history[0].target_time && r.url().includes("/explain/shap"),
  );
  release();
  await oldResponse;
  await expect(page.locator(".shap-baseline-row")).toContainText(
    rounded(history[1].predicted),
  );
});

test("a late dashboard response cannot revert a newer horizon", async ({
  page,
}) => {
  await enter(page);
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const delayed: Promise<void>[] = [];
  await page.route("**/api/v1/**", async (route) => {
    if (new URL(route.request().url()).searchParams.get("horizon") === "3") {
      const response = await route.fetch();
      const completion = held.then(() => route.fulfill({ response }));
      delayed.push(completion);
      await completion;
    } else await route.continue();
  });
  await page.getByLabel("Forecast horizon").selectOption("3");
  await expect.poll(() => delayed.length).toBeGreaterThanOrEqual(3);
  await page.getByLabel("Forecast horizon").selectOption("6");
  await expect(page.getByText("+6 hours forecast horizon")).toBeVisible();
  release();
  await Promise.all(delayed);
  await expect(page.getByLabel("Forecast horizon")).toHaveValue("6");
  await expect(page.getByText("+6 hours forecast horizon")).toBeVisible();
});

test("unsupported explanations show a clear fallback", async ({ page }) => {
  await enter(page);
  await page.route("**/api/v1/forecast/explain/shap?*", (route) =>
    route.fulfill({
      status: 409,
      json: { detail: "SHAP unavailable for this baseline model." },
    }),
  );
  await page.getByRole("button", { name: "Explain this forecast" }).click();
  await expect(page.getByRole("alert")).toContainText("SHAP unavailable");
  await expect(page.getByLabel("Historical replay position")).toBeEnabled();
});

test("Copilot sends the active replay context and displays grounded local fixture facts", async ({
  page,
  request,
}) => {
  await enter(page);
  await page.getByLabel("Forecast horizon").selectOption("6");
  await expect(page.getByText("+6 hours forecast horizon")).toBeVisible();
  const history: HistoryPoint[] = await (
    await request.get(`${apiUrl}/api/v1/history?horizon=6&limit=48`)
  ).json();
  await page.getByLabel("Historical replay position").fill("0");
  const selected = history[0];
  await page.route("**/api/v1/copilot/status", (route) =>
    route.fulfill({
      json: {
        configured: true,
        provider: "local-test-fixture",
        tools: ["get_traffic_forecast"],
        detail: "Mock provider transport",
      },
    }),
  );
  await page.route("**/api/v1/copilot/chat", async (route) => {
    const payload = route.request().postDataJSON();
    expect(payload.horizon).toBe(6);
    expect(payload.target_time).toBe(selected.target_time);
    expect(payload.issue_time).toBe(selected.issue_time);
    const params = new URLSearchParams({
      horizon: String(payload.horizon),
      target_time: payload.target_time,
    });
    const forecast = await (
      await request.get(`${apiUrl}/api/v1/forecast/latest?${params}`)
    ).json();
    await route.fulfill({
      json: {
        answer: `Historical forecast: ${forecast.predicted_volume} vehicles/hour, target ${forecast.target_time}. Recorded observation: ${forecast.actual}. Vehicles are simulated.`,
        model: "local-test-fixture",
        tools_used: ["get_traffic_forecast"],
        evidence: [{ tool: "get_traffic_forecast", result: forecast }],
        context: forecast,
      },
    });
  });
  await page.getByRole("button", { name: "AI Copilot", exact: true }).click();
  await page
    .getByLabel("Ask FlowCast Copilot")
    .fill("What is the selected forecast?");
  await page.getByRole("button", { name: "Ask Copilot", exact: true }).click();
  await expect(page.locator(".copilot-msg.assistant")).toContainText(
    String(selected.predicted),
  );
  await expect(page.locator(".copilot-msg.assistant")).toContainText(
    selected.target_time,
  );
  await expect(page.locator(".copilot-msg.assistant")).toContainText(
    "simulated",
  );
});

test("Copilot rejects a response for another horizon", async ({ page }) => {
  await enter(page);
  await page.route("**/api/v1/copilot/status", (route) =>
    route.fulfill({
      json: {
        configured: true,
        provider: "local-test-fixture",
        tools: [],
        detail: "Mock provider transport",
      },
    }),
  );
  await page.route("**/api/v1/copilot/chat", (route) =>
    route.fulfill({
      json: {
        answer: "Incorrect context",
        model: "local-test-fixture",
        tools_used: [],
        evidence: [],
        context: {
          issue_time: "wrong",
          target_time: "wrong",
          horizon_hours: 24,
          model_version: "wrong",
        },
      },
    }),
  );
  await page.getByRole("button", { name: "AI Copilot", exact: true }).click();
  await page.getByLabel("Ask FlowCast Copilot").fill("What is the forecast?");
  await page.getByRole("button", { name: "Ask Copilot", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("different forecast");
  await expect(page.locator(".copilot-msg.assistant")).toHaveCount(0);
});

test("saving alert preferences refreshes the current selection after a horizon change", async ({
  page,
}) => {
  await page.route("**/api/v1/auth/me", (route) =>
    route.fulfill({
      json: {
        user: { id: 123, name: "Alert test", email: "alerts@example.test" },
      },
    }),
  );
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let started!: () => void;
  const startedPromise = new Promise<void>((resolve) => {
    started = resolve;
  });
  await page.route(
    "**/api/v1/intelligence/alerts/preferences",
    async (route) => {
      if (route.request().method() === "PUT") {
        started();
        await held;
      }
      await route.fulfill({
        json: {
          volume_threshold: 100,
          uncertainty_width_threshold: 1000,
          dismissed_ids: [],
        },
      });
    },
  );
  await page.goto("/");
  await expect(page.getByLabel("Historical replay position")).toBeVisible();
  await page.getByRole("button", { name: "Traffic advisory alerts" }).click();
  const alerts = page.getByRole("region", { name: "Advisory alerts" });
  await alerts.getByRole("button", { name: "Save", exact: true }).click();
  await startedPromise;
  const currentResponse = page.waitForResponse(
    (r) =>
      r.url().includes("/intelligence/alerts?") &&
      new URL(r.url()).searchParams.get("horizon") === "6",
  );
  await page.getByLabel("Forecast horizon").selectOption("6");
  await currentResponse;
  await expect(page.getByText("+6 hours forecast horizon")).toBeVisible();
  const refreshed = page.waitForResponse((r) =>
    r.url().includes("/intelligence/alerts?"),
  );
  release();
  const response = await refreshed;
  expect(new URL(response.url()).searchParams.get("horizon")).toBe("6");
  expect((await response.json()).context.horizon_hours).toBe(6);
  await expect(alerts).toContainText("Advisory alerts (+6h)");
});

test("editing weather inputs invalidates a pending scenario result", async ({
  page,
}) => {
  await enter(page);
  await page.getByRole("button", { name: "Model lab", exact: true }).click();
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let started!: () => void;
  const startedPromise = new Promise<void>((resolve) => {
    started = resolve;
  });
  await page.route("**/api/v1/scenarios/weather", async (route) => {
    const response = await route.fetch();
    if (route.request().postDataJSON().rain_1h === 10) {
      started();
      await held;
    }
    await route.fulfill({ response });
  });
  await page.getByRole("button", { name: "Run scenario" }).click();
  await startedPromise;
  await page.getByLabel("Rainfall slider").fill("20");
  await expect(
    page.getByRole("button", { name: "Run scenario" }),
  ).toBeEnabled();
  const oldResponse = page.waitForResponse((r) =>
    r.url().includes("/scenarios/weather"),
  );
  release();
  await (await oldResponse).finished();
  await expect(page.locator(".scenario-result")).toHaveCount(0);
  const newResponse = page.waitForResponse((r) =>
    r.url().includes("/scenarios/weather"),
  );
  await page.getByRole("button", { name: "Run scenario" }).click();
  expect((await (await newResponse).json()).overrides.rain_1h).toBe(20);
  await expect(page.locator(".scenario-result")).toBeVisible();
});
