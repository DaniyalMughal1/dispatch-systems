import { expect, test } from "@playwright/test";

test.describe("Dispatch a Day", () => {
  test("shows the recorded plan with engine metrics and syncs selection", async ({ page }) => {
    await page.goto("/#dispatch-a-day");
    const metrics = page.getByLabel("Proposal metrics");
    await expect(metrics).toContainText("48");
    await expect(metrics).toContainText("Proven optimal");
    await expect(metrics).toContainText("0 violations");
    await expect(page.getByRole("region", { name: /Map of Toronto/ }).locator(".maplibregl-canvas")).toBeVisible();

    // A vehicle lane opens the vehicle inspector.
    await page.locator("svg text", { hasText: /^W1$/ }).first().click();
    await expect(page.getByRole("complementary", { name: "Inspector" })).toContainText("Accessible van W1");

    // An unscheduled trip explains itself with the engine's reason code.
    await page.getByRole("button", { name: "← All vehicles" }).click();
    await page.getByRole("button", { name: /T21/ }).first().click();
    await expect(page.getByRole("complementary", { name: "Inspector" })).toContainText("insufficient_wheelchair_capacity");
  });

  test("loads a recorded what-if, compares it and returns to the original", async ({ page }) => {
    await page.goto("/#dispatch-a-day");
    await page.getByRole("tab", { name: "What if" }).click();
    await page.getByRole("radio", { name: /Vehicle availability/ }).click();
    await page.getByRole("button", { name: /W3 goes off the road at 11:00/ }).click();
    await expect(page.getByText("Recorded", { exact: true }).first()).toBeVisible();
    await expect(page.getByLabel("Proposal metrics")).toContainText("47");
    await expect(page.getByRole("complementary", { name: "Inspector" })).toContainText("Coverage changes (1)");
    await page.getByRole("button", { name: "Original", exact: true }).click();
    await expect(page.getByLabel("Proposal metrics")).toContainText("48");
    await page.getByRole("button", { name: "Back to the original plan" }).click();
    await expect(page.getByText("Original plan ·")).toBeVisible();
  });

  test("states that live solving is not configured", async ({ page }) => {
    await page.goto("/#dispatch-a-day");
    await page.getByRole("tab", { name: "What if" }).click();
    await expect(page.getByText(/No live solver is configured/)).toBeVisible();
  });
});

test.describe("You vs. CP-SAT", () => {
  test("validates hand assignments with the in-browser Python validator", async ({ page }) => {
    await page.goto("/#challenge");
    await expect(page.getByText(/Validator: Python 3\.12/)).toBeVisible({ timeout: 60_000 });

    await page.getByRole("button", { name: /^C1\b/ }).click();
    await page.getByRole("button", { name: "Assign C1 here" }).nth(1).click();
    await expect(page.getByText(/✓ Valid\. 1 trips placed/)).toBeVisible();

    // A wheelchair rider on a van without a wheelchair position: the validator says why.
    await page.getByRole("button", { name: /^C2\b/ }).click();
    await page.getByRole("button", { name: "Assign C2 here" }).nth(1).click();
    await expect(page.getByText("wheelchair_capacity_exceeded").first()).toBeVisible();
    await expect(page.getByText("vehicle_type_incompatible").first()).toBeVisible();

    await page.getByRole("button", { name: "Reset" }).click();
    await expect(page.getByText("Trips to assign · 10")).toBeVisible();

    await page.getByRole("button", { name: /Reveal CP-SAT/ }).click();
    await expect(page.getByText(/proven maximum/).first()).toBeVisible();
    await expect(page.getByText(/objective 9 = bound 9/)).toBeVisible();
  });
});

test.describe("The Envelope", () => {
  test("shows recorded runs and the before/after selector", async ({ page }) => {
    await page.goto("/#envelope");
    await expect(page.getByText("full-day requests, proven optimal")).toBeVisible();
    await page.getByRole("button", { name: /Manhattan 20\/4/ }).first().click();
    await expect(page.getByRole("heading", { name: "Manhattan 20/4" })).toBeVisible();
    await page.getByRole("button", { name: "Before profile selector" }).click();
    await expect(page.getByText("Not proven within the 30 s guard · no schedule returned")).toBeVisible();
  });
});

test("mobile layout has no horizontal page overflow", async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  await page.goto("/");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await context.close();
});
