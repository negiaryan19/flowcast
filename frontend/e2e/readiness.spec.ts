import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";

const api = "http://127.0.0.1:8765";

test("all workspace pages fit phone, tablet and desktop viewports", async ({
  page,
}) => {
  await enter(page);
  for (const [width, height] of [
    [390, 844],
    [768, 1024],
    [1440, 900],
  ]) {
    await page.setViewportSize({ width, height });
    for (const label of [
      "Overview",
      "Network explorer",
      "Forecast history",
      "Traffic intelligence",
      "Model lab",
      "AI Copilot",
      "System health",
      "Reports",
      "Data sources",
      "Settings",
    ]) {
      if (width < 761)
        await page.getByRole("button", { name: "Open navigation" }).click();
      await go(page, label);
      await expect(page.locator("#main-content h1")).toHaveText(
        label === "Overview" ? "The road ahead, in focus." : label,
      );
      await expect
        .poll(
          async () =>
            page.evaluate(() => ({
              viewport: innerWidth,
              width: document.documentElement.scrollWidth,
              overflowing: [...document.querySelectorAll("body *")]
                .filter((e) => e.getBoundingClientRect().right > innerWidth + 1)
                .slice(0, 10)
                .map((e) => ({
                  tag: e.tagName,
                  cls: typeof e.className === "string" ? e.className : "svg",
                  right: e.getBoundingClientRect().right,
                  overflow: getComputedStyle(e).overflowX,
                })),
            })),
          { message: `${label} at ${width}px` },
        )
        .toMatchObject({ width });
    }
  }
  await page
    .getByRole("button", { name: "Search workspace", exact: true })
    .click();
  await page.getByRole("button", { name: "Close search", exact: true }).click();
  await expect(page.getByRole("dialog")).not.toBeVisible();
  await page.keyboard.press("ControlOrMeta+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).not.toBeVisible();
});

test("unavailable WebGL keeps forecast and history usable", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (
      ...args: Parameters<typeof original>
    ) {
      if (String(args[0]).includes("webgl")) return null;
      return original.apply(this, args);
    } as typeof original;
  });
  await enter(page);
  await expect(page.locator(".map-error")).toContainText(
    "3D rendering is unavailable",
  );
  await expect(
    page.getByRole("button", { name: "Zoom in", exact: true }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Explore forecast history" }).click();
  await expect(page.locator(".history-panel tbody tr")).toHaveCount(48);
});

test("Copilot suggestions and clear work without a delayed history overwriting answers", async ({
  page,
}) => {
  await signIn(page);
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/v1/copilot/status", (route) =>
    route.fulfill({
      json: {
        configured: true,
        provider: "mock",
        tools: [],
        detail: "Mock transport",
      },
    }),
  );
  await page.route("**/api/v1/copilot/history", async (route) => {
    if (route.request().method() === "DELETE")
      return route.fulfill({ json: { status: "cleared" } });
    await held;
    await route.fulfill({
      json: [{ role: "assistant", content: "Stale history", tools_used: [] }],
    });
  });
  await page.route("**/api/v1/copilot/chat", (route) => {
    const payload = route.request().postDataJSON();
    return route.fulfill({
      json: {
        answer: `Transport fixture: ${payload.question}`,
        tools_used: [],
        model: "mock",
        evidence: [],
        context: { ...payload, horizon_hours: payload.horizon },
      },
    });
  });
  await go(page, "AI Copilot");
  await expect(page.locator(".suggestion-chip")).toHaveCount(6);
  for (let i = 0; i < 6; i++) {
    await page.locator(".suggestion-chip").nth(i).click();
    await expect(page.locator(".copilot-msg.assistant")).toHaveCount(i + 1);
  }
  const response = page.waitForResponse((r) =>
    r.url().endsWith("/copilot/history"),
  );
  release();
  await (await response).finished();
  await expect(page.locator(".copilot-thread")).not.toContainText(
    "Stale history",
  );
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.locator(".copilot-msg")).toHaveCount(0);
});
async function enter(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  await expect(page.getByLabel("Historical replay position")).toBeVisible();
}
async function go(page: Page, name: string) {
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", {
      name: name === "Network explorer" ? "Network explorer 3D" : name,
      exact: true,
    })
    .click();
}
async function download(page: Page, label: string) {
  const result = page.waitForEvent("download");
  await page.getByRole("button", { name: label, exact: true }).click();
  const file = await result;
  return readFile((await file.path())!, "utf8");
}
async function signIn(page: Page) {
  const email = `readiness-${Date.now()}-${Math.random()}@example.test`;
  const registration = await page.request.post(`${api}/api/v1/auth/register`, {
    data: {
      name: "Readiness Analyst",
      email,
      password: "Readiness!Password2026",
    },
  });
  expect(registration.status()).toBe(201);
  await page.goto("/");
  await expect(page.getByLabel("Historical replay position")).toBeVisible();
  return email;
}

test("navigation, search, history controls, chart selection and report exports", async ({
  page,
}) => {
  await enter(page);
  for (const horizon of [3, 6, 12, 24, 1]) {
    await page.getByLabel("Forecast horizon").selectOption(String(horizon));
    await expect(
      page.getByText(
        `+${horizon} hour${horizon === 1 ? "" : "s"} forecast horizon`,
      ),
    ).toBeVisible();
  }
  for (const count of [24, 72, 48]) {
    await page
      .getByRole("button", { name: `${count} records`, exact: true })
      .click();
    await expect(page.getByLabel("Historical replay position")).toHaveAttribute(
      "max",
      String(count - 1),
    );
  }
  const slider = page.getByLabel("Historical replay position");
  await slider.fill("0");
  await page.locator("svg.traffic-chart").focus();
  await page.keyboard.press("ArrowRight");
  await expect(slider).toHaveValue("1");
  await page.locator("svg.traffic-chart rect").first().click();
  await expect(slider).toHaveValue("0");
  await page.getByRole("button", { name: "Play replay", exact: true }).click();
  await expect.poll(() => slider.inputValue()).not.toBe("0");
  await page.getByRole("button", { name: "Pause replay", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Play replay", exact: true }),
  ).toBeVisible();
  expect(await download(page, "Export data")).toContain(
    "issue_time,target_time,horizon_hours,model_version",
  );
  await page.getByRole("button", { name: "Dismiss notification" }).click();
  await expect(page.locator(".toast")).toHaveCount(0);
  await page.getByRole("button", { name: "Explore forecast history" }).click();
  await page
    .getByLabel("Filter observations by date or time")
    .fill("not-a-date");
  await expect(page.locator(".history-panel")).toContainText("0 records");
  await page.getByLabel("Filter observations by date or time").fill(":00");
  await expect(page.locator(".history-panel tbody tr")).toHaveCount(48);
  await page.keyboard.press("ControlOrMeta+k");
  await page
    .getByRole("textbox", { name: "Search workspace" })
    .fill("does-not-exist");
  await expect(page.getByText(/No views match/)).toBeVisible();
  await page.getByRole("textbox", { name: "Search workspace" }).fill("Reports");
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Reports" })
    .click();
  expect(await download(page, "Download CSV")).toContain("absolute_error");
  expect(
    JSON.parse(await download(page, "Download evaluation")).horizon_hours,
  ).toBe(1);
  await page.evaluate(() => {
    window.print = () => {
      document.body.dataset.printed = "true";
    };
  });
  await page.getByRole("button", { name: "Print report" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-printed", "true");
  await go(page, "Data sources");
  await expect(
    page.getByRole("link", { name: "View original dataset" }),
  ).toHaveAttribute("href", /archive\.ics\.uci\.edu\/dataset\/492/);
  await go(page, "Traffic intelligence");
  for (const [filter, count] of [
    ["Weekdays", 5],
    ["Weekends", 2],
    ["All days", 7],
  ] as const) {
    await page.getByRole("button", { name: filter, exact: true }).click();
    await expect(page.locator(".heatmap-row")).toHaveCount(count);
  }
  expect((await download(page, "Export heatmap CSV")).split("\n")).toHaveLength(
    169,
  );
  await go(page, "System health");
  await expect(page.getByText("HISTORICAL REPLAY DRIFT")).toBeVisible();
  await go(page, "Network explorer");
  await page.locator(".map-sensor-card").click();
  await expect(page.getByText("About this location")).toBeVisible();
  await page.getByRole("button", { name: "Open model lab" }).click();
  await expect(
    page.getByRole("heading", { name: "Performance, compared" }),
  ).toBeVisible();
});

test("settings persist, reset, mobile navigation and account sign-in lifecycle", async ({
  page,
}) => {
  const email = await signIn(page);
  await page
    .getByRole("button", { name: "Workspace settings", exact: true })
    .click();
  for (const title of [
    "Start with the 3D map",
    "Reduce motion",
    "Compact large numbers",
  ]) {
    await page.getByRole("switch", { name: title }).click();
  }
  await page.reload();
  await expect(
    page.getByRole("switch", { name: "Reduce motion" }),
  ).toHaveAttribute("aria-checked", "true");
  await expect(
    page.getByRole("switch", { name: "Start with the 3D map" }),
  ).toHaveAttribute("aria-checked", "false");
  await page.getByRole("button", { name: "Reset preferences" }).click();
  await expect(
    page.getByRole("switch", { name: "Reduce motion" }),
  ).toHaveAttribute("aria-checked", "false");
  await page
    .locator("#main-content")
    .getByRole("button", { name: "Sign out", exact: true })
    .click();
  await page.getByRole("button", { name: "Need help?" }).click();
  await expect(page.locator(".help-panel")).toBeVisible();
  await page.getByRole("button", { name: "Account help", exact: true }).click();
  await expect(page.locator(".help-panel")).toHaveCount(0);
  await page.getByLabel("Email address").fill(email);
  await page.locator('input[name="password"]').fill("wrong-password");
  await page.getByRole("button", { name: "Show password" }).click();
  await expect(page.locator('input[name="password"]')).toHaveAttribute(
    "type",
    "text",
  );
  await page.getByRole("button", { name: "Hide password" }).click();
  await page.getByRole("button", { name: "Sign in to FlowCast" }).click();
  await expect(page.getByRole("alert")).toContainText("incorrect");
  await page.locator('input[name="password"]').fill("Readiness!Password2026");
  await page.getByRole("button", { name: "Sign in to FlowCast" }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open navigation" }).click();
  await go(page, "Overview");
  await expect(page.getByLabel("Historical replay position")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("map camera, buildings, flow, fullscreen and rendering failure fallback", async ({
  page,
}) => {
  await page.route("https://tiles.openfreemap.org/styles/dark", (route) =>
    route.fulfill({
      json: {
        version: 8,
        sources: {},
        layers: [
          {
            id: "background",
            type: "background",
            paint: { "background-color": "#17231e" },
          },
        ],
      },
    }),
  );
  await page.route("https://tiles.openfreemap.org/planet", (route) =>
    route.fulfill({
      json: {
        tilejson: "3.0.0",
        tiles: [],
        vector_layers: [{ id: "building", fields: {} }],
      },
    }),
  );
  await enter(page);
  await expect(
    page.getByRole("button", { name: "2D", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "2D", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "2D", exact: true }),
  ).toHaveClass("selected");
  await page.getByRole("button", { name: "Isometric 3D", exact: true }).click();
  for (const label of ["Zoom in", "Zoom out", "Recenter map"])
    await page.getByRole("button", { name: label, exact: true }).click();
  for (const label of [
    "Toggle 3D buildings",
    "Toggle simulated corridor flow",
  ]) {
    const control = page.getByRole("button", { name: label });
    await control.click();
    await expect(control).toHaveAttribute("aria-pressed", "false");
    await control.click();
    await expect(control).toHaveAttribute("aria-pressed", "true");
  }
  await page
    .getByRole("button", { name: "Fullscreen map", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Exit fullscreen", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Exit fullscreen", exact: true })
    .click();
  await page.evaluate(() => {
    HTMLElement.prototype.requestFullscreen = async () => {
      throw new Error("Denied");
    };
  });
  await page
    .getByRole("button", { name: "Fullscreen map", exact: true })
    .click();
  await expect(page.locator(".map-error")).toContainText(
    "Fullscreen is unavailable",
  );
});

test("dashboard errors are retryable and charts use the stored interval", async ({
  page,
}) => {
  let fail = true;
  await page.route("**/api/v1/history?*", async (route) => {
    if (fail)
      return route.fulfill({
        status: 503,
        json: { detail: "Test data outage" },
      });
    const response = await route.fetch();
    const rows = await response.json();
    rows.at(-1).prediction_intervals["90"] = {
      level: 0.9,
      lower: 111,
      upper: 9999,
    };
    await route.fulfill({ json: rows });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Explore demo workspace" }).click();
  await expect(page.getByRole("alert")).toContainText("Test data outage");
  fail = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator(".chart-band-legend strong").first()).toHaveText(
    "111–9,999",
  );
  await expect(page.locator(".forecast-interval strong")).toHaveText(
    "111–9,999 veh/h",
  );
  await page.getByRole("button", { name: "Refresh forecast data" }).click();
  await expect(page.getByLabel("Historical replay position")).toBeVisible();
});

test("saved scenario retry, all weather inputs, duplication, export and original context", async ({
  page,
}) => {
  await signIn(page);
  let fail = true;
  await page.route("**/api/v1/scenarios/recent?*", (route) =>
    fail
      ? route.fulfill({ status: 503, json: { detail: "Storage unavailable" } })
      : route.continue(),
  );
  await go(page, "Model lab");
  await expect(page.getByRole("alert")).toContainText(
    "Saved scenarios could not be loaded",
  );
  fail = false;
  await page.getByRole("button", { name: "Retry saved scenarios" }).click();
  await expect(
    page.getByText("No saved scenarios yet.", { exact: false }),
  ).toBeVisible();
  const fields = page.locator('.scenario-inputs input[type="number"]');
  for (const [i, value] of ["290", "7", "0", "50"].entries())
    await fields.nth(i).fill(value);
  await page
    .getByLabel("Scenario label (optional, saved when signed in)")
    .fill('=HYPERLINK("https://example.test")');
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(page.locator(".saved-scenarios tbody tr")).toHaveCount(1);
  await page.getByRole("button", { name: "Duplicate", exact: true }).click();
  await expect(
    page.getByLabel("Scenario label (optional, saved when signed in)"),
  ).toHaveValue('=HYPERLINK("https://example.test") copy');
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(page.locator(".saved-scenarios tbody tr")).toHaveCount(2);
  const exported = await download(page, "Export scenarios CSV");
  expect(exported).toContain(
    "issue_time,target_time,horizon_hours,model_version",
  );
  expect(exported).toContain('"\'=HYPERLINK(""https://example.test"")"');
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await expect(fields.nth(1)).toHaveValue("10");
  await expect(page.locator(".scenario-result")).toHaveCount(0);
  await page.getByLabel("Forecast horizon").selectOption("3");
  await expect(
    page.getByRole("button", { name: "Duplicate", exact: true }).first(),
  ).toBeDisabled();
});

test("Copilot status retry and clear failure preserve conversation", async ({
  page,
}) => {
  await signIn(page);
  let failStatus = true;
  await page.route("**/api/v1/copilot/status", (route) =>
    route.fulfill(
      failStatus
        ? { status: 503, json: { detail: "Unavailable" } }
        : {
            json: {
              configured: true,
              provider: "mock",
              tools: [],
              detail: "Mock transport",
            },
          },
    ),
  );
  await page.route("**/api/v1/copilot/history", (route) =>
    route.fulfill(
      route.request().method() === "DELETE"
        ? { status: 503, json: { detail: "Storage outage" } }
        : {
            json: [
              {
                role: "assistant",
                content: "Previously grounded message",
                tools_used: [],
              },
            ],
          },
    ),
  );
  await go(page, "AI Copilot");
  await expect(page.getByRole("alert")).toContainText(
    "Copilot status is unavailable",
  );
  failStatus = false;
  await page.getByRole("button", { name: "Retry Copilot status" }).click();
  await expect(page.getByLabel("Ask FlowCast Copilot")).toBeEnabled();
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "messages have been preserved",
  );
  await expect(page.locator(".copilot-msg.assistant")).toContainText(
    "Previously grounded message",
  );
});
