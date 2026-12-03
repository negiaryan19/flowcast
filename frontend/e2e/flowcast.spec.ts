import { expect, test } from "@playwright/test";

test.describe("FlowCast V2 End-to-End Platform Verification", () => {
  test("explores demo workspace across horizons, SHAP explainability, heatmap, diagnostics, health, copilot and alerts", async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        const text = msg.text();
        if (
          !text.includes("openfreemap.org") &&
          !text.includes("fonts.g") &&
          !text.includes("Failed to load resource")
        ) {
          errors.push(text);
        }
      }
    });

    await page.goto("/", { waitUntil: "domcontentloaded" });
    await expect(
      page.getByRole("heading", { name: /Welcome back\./i }),
    ).toBeVisible();

    await page.getByRole("button", { name: /Explore demo workspace/i }).click();
    await expect(
      page.getByRole("heading", { name: /The road ahead, in focus\./i }),
    ).toBeVisible();

    // Switch multi-horizon forecast selector (+1h -> +6h -> +24h -> +1h)
    const horizonSelect = page.getByLabel("Forecast horizon");
    await horizonSelect.selectOption("6");
    await expect(page.getByText("+6 hours forecast horizon")).toBeVisible();
    await horizonSelect.selectOption("24");
    await expect(page.getByText("+24 hours forecast horizon")).toBeVisible();
    await horizonSelect.selectOption("1");
    await expect(page.getByText("+1 hour forecast horizon")).toBeVisible();

    // Confidence level switcher on Overview forecast card
    await page.getByRole("button", { name: "80%" }).click();
    await expect(
      page.getByText("80% prediction interval", { exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: "95%" }).click();
    await expect(
      page.getByText("95% prediction interval", { exact: true }),
    ).toBeVisible();

    // Explain this forecast (SHAP waterfall & sensitivity toggle)
    await page.getByRole("button", { name: "Explain this forecast" }).click();
    await expect(page.locator(".shap-baseline-row")).toBeVisible();
    await expect(page.locator(".explain-summary")).toBeVisible();
    await expect(page.locator(".explain-bar-row").first()).toBeVisible();
    await page.getByRole("button", { name: "Sensitivity" }).click();
    await expect(page.locator(".shap-baseline-row")).toHaveCount(0);
    await expect(page.locator(".explain-bar-row").first()).toBeVisible();

    // Traffic advisory alert bell popover
    await page.getByRole("button", { name: "Traffic advisory alerts" }).click();
    const alertRegion = page.getByRole("region", { name: "Advisory alerts" });
    await expect(alertRegion).toBeVisible();
    await alertRegion.getByLabel("Volume ≥").fill("100");
    await alertRegion.getByRole("button", { name: "Apply" }).click();
    await expect(alertRegion.locator(".alert-item").first()).toBeVisible();
    await page.getByRole("button", { name: "Traffic advisory alerts" }).click();

    // Traffic intelligence: weekday/hour heatmap + filters + anomalies
    await page.getByRole("button", { name: "Traffic intelligence" }).click();
    await expect(
      page.getByRole("heading", { name: "When the corridor moves" }),
    ).toBeVisible();
    await expect(page.getByText("Peak hour")).toBeVisible();
    await page.getByRole("button", { name: "Weekdays" }).click();
    await expect(page.getByText("Fri")).toBeVisible();
    await page.getByRole("button", { name: "Weekends" }).click();
    await expect(page.getByText("Sun")).toBeVisible();
    await page.getByRole("button", { name: "All days" }).click();
    await expect(
      page.getByRole("heading", { name: /Observed anomalies through/i }),
    ).toBeVisible();

    // Model lab: leaderboard, residual diagnostics, global importance, scenario warnings
    await page.getByRole("button", { name: "Model lab" }).click();
    await expect(
      page.getByRole("heading", { name: "Performance, compared" }),
    ).toBeVisible();
    await expect(page.getByText("Test R²")).toBeVisible();
    await expect(
      page.getByRole("heading", {
        name: /Model diagnostics & residual error analysis/i,
      }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { name: /Global feature importance/i }),
    ).toBeVisible();

    // Out-of-distribution weather warning in counterfactual scenario simulator
    await page.getByLabel("Rainfall slider").fill("150");
    await page.getByRole("button", { name: "Run scenario" }).click();
    await expect(page.locator(".scenario-warnings")).toContainText("Warning:");

    // System health monitoring view
    await page.getByRole("button", { name: "System health" }).click();
    await expect(page.getByText("HISTORICAL REPLAY DRIFT")).toBeVisible();
    await expect(page.getByText("Database backend")).toBeVisible();

    // AI Copilot honest disabled-key status check
    await page.getByRole("button", { name: "AI Copilot" }).click();
    await expect(
      page.getByText(/Set GEMINI_API_KEY on the server/i),
    ).toBeVisible();

    expect(errors).toEqual([]);
  });

  test("authenticates a user, persists saved weather scenario CRUD and alerts, and fits mobile viewport", async ({
    page,
  }) => {
    const email = `playwright-${Date.now()}@example.test`;

    await page.goto("/", { waitUntil: "domcontentloaded" });
    await page.getByRole("tab", { name: "Create account" }).click();
    await page.getByLabel("Full name").fill("Playwright Analyst");
    await page.getByLabel("Email address").fill(email);
    await page.locator('input[name="password"]').fill("StrongFlowcast!2026");
    await page.getByRole("button", { name: "Create your account" }).click();

    await expect(
      page.getByRole("heading", { name: /The road ahead, in focus\./i }),
    ).toBeVisible();

    // Create, rename, and delete a saved weather scenario
    await page.getByRole("button", { name: "Model lab", exact: true }).click();
    await page
      .getByLabel("Scenario label (optional, saved when signed in)")
      .fill("Morning drizzle");
    await page.getByRole("button", { name: "Run scenario" }).click();
    await expect(page.getByText("Morning drizzle").first()).toBeVisible();

    await page.getByRole("button", { name: "Rename" }).first().click();
    await page.getByLabel("Scenario name").fill("Heavy snow check");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Heavy snow check").first()).toBeVisible();

    await page.getByRole("button", { name: "Delete" }).first().click();
    await expect(page.getByText("Heavy snow check")).toHaveCount(0);

    // Save alert preferences + acknowledge alerts
    await page.getByRole("button", { name: "Traffic advisory alerts" }).click();
    const alertRegion = page.getByRole("region", { name: "Advisory alerts" });
    await alertRegion.getByLabel("Volume ≥").fill("100");
    await alertRegion.getByRole("button", { name: "Save" }).click();
    await expect(alertRegion.locator(".alert-item").first()).toBeVisible();
    await expect(page.locator(".alert-badge")).toBeVisible();
    await alertRegion.getByRole("button", { name: "Mark all read" }).click();
    await expect(page.locator(".alert-badge")).toHaveCount(0);
    await page.getByRole("button", { name: "Traffic advisory alerts" }).click();

    // Mobile responsive check (390x844) without horizontal document overflow
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page
      .getByRole("navigation", { name: "Main navigation" })
      .getByRole("button", { name: "Overview" })
      .click();
    const hasOverflow = await page.evaluate(
      () =>
        document.documentElement.scrollWidth >
        document.documentElement.clientWidth,
    );
    expect(hasOverflow).toBe(false);
  });
});
