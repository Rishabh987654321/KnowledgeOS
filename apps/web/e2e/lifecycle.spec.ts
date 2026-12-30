import { expect, type Page } from "@playwright/test";
import { createCollection, createOrganization, join, newPerson, test, unique } from "./helpers";

const QUESTION = "How many days of annual leave do employees receive?";
const leave = (name: string, days: string) => ({
  name,
  mimeType: "text/markdown",
  buffer: Buffer.from(`# Annual leave\n\nEmployees receive ${days} days of annual leave.`),
});

async function ask(page: Page, org: string) {
  await page.goto(`/org/${org}/chat`);
  await page.getByLabel("Your question").fill(QUESTION);
  await page.getByLabel("Your question").press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Answer ready" })).toHaveCount(1);
  return page.getByRole("main");
}

test("replace, go back, reindex and delete a document", async ({ browser }, info) => {
  test.setTimeout(90_000);
  const { page, email } = await newPerson(browser);
  const org = unique("life");
  await createOrganization(page, org);
  await createCollection(page, "Rules");
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByLabel("Files to upload").setInputFiles(leave("Leave 2026.md", "twenty"));
  const table = page.getByRole("table", { name: "Documents" });
  await expect(table.getByRole("row", { name: /Leave/ })).toContainText("Ready", { timeout: 20_000 });
  await table.getByRole("link", { name: "Leave 2026" }).click();
  await expect(page.getByRole("heading", { name: "Leave 2026" })).toBeVisible();
  const address = page.url();
  const versions = page.getByRole("list", { name: "Versions" });
  const version = (number: number) =>
    versions.getByRole("listitem").filter({ hasText: `Version ${number}` });

  // A broken replacement says so, and the first version stays.
  await page.getByLabel("New version").setInputFiles({ ...leave("Bad.md", ""), buffer: Buffer.from("  ") });
  await expect(version(2)).toContainText("Failed", { timeout: 20_000 });
  await expect(version(1)).toContainText("(active)");
  await expect(page.getByText("answers use the active one below")).toBeVisible();

  await page.getByLabel("New version").setInputFiles(leave("Leave 2027.md", "thirty"));
  await expect(version(3)).toContainText("(active)", { timeout: 20_000 });
  await expect(page.getByRole("heading", { name: "Leave 2027" })).toBeVisible();
  await expect(await ask(page, org)).toContainText("thirty days");

  await page.goto(address);
  await page.getByRole("button", { name: "Use version 1" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Use this version" }).click();
  await expect(version(1)).toContainText("(active)");
  await expect(page.getByRole("heading", { name: "Leave 2026" })).toBeVisible();
  await expect(page.getByRole("definition").filter({ hasText: "Leave 2026.md" })).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download version 3" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("Leave 2027.md");

  await page.getByRole("button", { name: "Reindex" }).click();
  await expect(page.getByText("Reindexing. The document can still be used")).toBeVisible();
  await expect(page.getByText("Reindexing.")).toHaveCount(0, { timeout: 20_000 });
  await page.screenshot({ path: info.outputPath("document.png"), fullPage: true });
  await expect(await ask(page, org)).toContainText("twenty days");
  const chat = page.url();

  await page.goto(address);
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("No documents yet")).toBeVisible();
  await page.goto(address);
  await expect(page.getByRole("heading", { name: "Document not found" })).toBeVisible();
  await page.goto(chat);
  await expect(page.getByRole("main")).toContainText("twenty days"); // the answer stays
  await expect(page.getByRole("list", { name: "Sources" })).toContainText("This source was deleted");

  await page.getByRole("link", { name: "Usage" }).click();
  await expect(page.getByText(/^2 of \d+/)).toBeVisible();
  await page.getByText("Show as a table").click();
  await expect(page.getByRole("table", { name: "Usage by day" }).getByRole("row").nth(1)).toContainText("2");
  await page.screenshot({ path: info.outputPath("usage.png"), fullPage: true });

  await page.getByRole("link", { name: "Settings" }).click();
  const log = page.getByRole("list", { name: "Audit log" });
  await expect(log.getByRole("listitem").first()).toContainText("Deleted a document");
  await expect(log.getByRole("listitem").first()).toContainText(email);
  await page.getByLabel("Show", { exact: true }).selectOption("collection");
  await expect(log.getByRole("listitem")).toHaveCount(1);
  await expect(log).toContainText("Created the collection “Rules”");
  await page.getByLabel("Show", { exact: true }).selectOption("");
  await expect(log).toContainText("to version 1");
  await page.screenshot({ path: info.outputPath("audit.png"), fullPage: true });
});

test("people who may only read see no way to change anything", async ({ browser }) => {
  const owner = await newPerson(browser);
  const org = unique("reads");
  await createOrganization(owner.page, org);
  const viewer = await newPerson(browser);
  await createCollection(owner.page, "Rules");
  await join(owner.page, viewer, org, "viewer");
  await owner.page.goto(`/org/${org}/documents`);
  await owner.page.getByLabel("Files to upload").setInputFiles(leave("Leave.md", "twenty"));
  const link = owner.page.getByRole("table").getByRole("link", { name: "Leave" });
  await link.click();
  await expect(owner.page.getByRole("heading", { name: "Leave" })).toBeVisible();
  await viewer.page.goto(owner.page.url());
  await expect(viewer.page.getByRole("button", { name: "Download", exact: true })).toBeVisible();
  for (const name of ["Replace", "Reindex", "Delete"]) {
    await expect(viewer.page.getByRole("button", { name })).toHaveCount(0);
  }
  await expect(viewer.page.getByRole("link", { name: "Usage" })).toHaveCount(0);
  await viewer.page.goto(`/org/${org}/usage`);
  await expect(viewer.page.getByText("Only owners and admins can see usage")).toBeVisible();
  await viewer.page.goto(`/org/${org}/settings`);
  await expect(viewer.page.getByText("Audit log")).toHaveCount(0);
});
