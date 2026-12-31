import { expect } from "@playwright/test";
import { createCollection, createOrganization, join, newPerson, test, unique } from "./helpers";

test("the dashboard shows each person what they can read", async ({ browser }, info) => {
  test.setTimeout(60_000);
  const owner = await newPerson(browser);
  const viewer = await newPerson(browser);
  const org = unique("dash");
  await createOrganization(owner.page, org);
  const steps = owner.page.getByRole("region", { name: "First steps" });
  await expect(steps).toContainText("0 of 4 done");
  await steps.getByRole("link", { name: "Create a collection" }).click();
  await expect(owner.page).toHaveURL(`/org/${org}/knowledge`);
  await createCollection(owner.page, "Pay", "private");
  await owner.page.goto(`/org/${org}/documents`);
  await owner.page.getByLabel("Files to upload").setInputFiles([
    { name: "Good.md", mimeType: "text/markdown", buffer: Buffer.from("# Leave\n\nTwenty days.") },
    { name: "Empty.md", mimeType: "text/markdown", buffer: Buffer.from("  \n") },
  ]);
  const table = owner.page.getByRole("table", { name: "Documents" });
  await expect(table.getByRole("row", { name: /Good/ })).toContainText("Ready", { timeout: 20_000 });
  await expect(table.getByRole("row", { name: /Empty/ })).toContainText("Failed", { timeout: 20_000 });

  await owner.page.getByRole("link", { name: "Dashboard" }).click();
  await expect(steps).toContainText("2 of 4 done");
  const counts = owner.page.getByRole("region", { name: "Documents you can read" });
  await expect(counts.getByRole("link", { name: /1\s*Ready/ })).toBeVisible();
  const failures = owner.page.getByRole("list", { name: "Needs attention" });
  await expect(failures).toContainText("There is no text in this file");
  await expect(owner.page.getByRole("region", { name: "Limits" }).getByText(/^2 of \d+/)).toBeVisible();
  await owner.page.screenshot({ path: info.outputPath("dashboard.png"), fullPage: true });
  await owner.page.setViewportSize({ width: 375, height: 800 });
  await owner.page.screenshot({ path: info.outputPath("dashboard-phone.png"), fullPage: true });
  await owner.page.setViewportSize({ width: 1280, height: 720 });
  await counts.getByRole("link", { name: /1\s*Failed/ }).click();
  await expect(table.getByRole("row")).toHaveCount(2); // the heading and the failed one

  await join(owner.page, viewer, org, "viewer");
  await expect(viewer.page.getByText("Documents you can read will be counted here")).toBeVisible();
  await expect(viewer.page.getByText("Limits")).toHaveCount(0);
  await expect(viewer.page.getByText("First steps")).toHaveCount(0);
  await expect(viewer.page.getByText("Empty")).toHaveCount(0);

  await owner.page.goto(`/org/${org}`);
  await expect(steps).toContainText("3 of 4 done"); // someone joined
  await steps.getByRole("button", { name: "Hide" }).click();
  await expect(steps).toHaveCount(0);
  await owner.page.reload();
  await expect(counts).toBeVisible();
  await expect(steps).toHaveCount(0);
});
