import { expect } from "@playwright/test";
import { test } from "./helpers";

test("shows live API and database health through the proxy", async ({ page }) => {
  await page.goto("/status");
  await expect(page.getByRole("heading", { name: "System status" })).toBeVisible();
  await expect(page.getByText("Working")).toHaveCount(2);
});

test("says so when the API stops answering", async ({ page }) => {
  await page.route("**/api/v1/health/*", (route) => route.fulfill({ status: 503, body: "{}" }));
  await page.goto("/status");
  await expect(page.getByText("The API isn't answering.")).toBeVisible();
  await page.unroute("**/api/v1/health/*");
  await page.getByRole("button", { name: "Check again" }).click();
  await expect(page.getByText("Working")).toHaveCount(2);
});
