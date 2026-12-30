import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import { createOrganization, newPerson, unique } from "./helpers";

const pdf = (name: string, text = "%PDF-1.7\nhello") => ({
  name,
  mimeType: "application/pdf",
  buffer: Buffer.from(text),
});

async function createCollection(page: Page, name: string, visibility: "org" | "private" = "org") {
  await page.getByRole("link", { name: "Knowledge Base" }).click();
  await page.getByRole("button", { name: "New collection" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Who can see it").selectOption(visibility);
  await page.getByRole("button", { name: "Create collection" }).click();
  await expect(page.getByRole("list", { name: "Collections" })).toContainText(name);
}

async function join(owner: Page, guest: { page: Page; email: string }, org: string, role: string) {
  await owner.goto(`/org/${org}/team`);
  await owner.getByRole("button", { name: "Invite someone" }).click();
  await owner.getByLabel("Email").fill(guest.email);
  await owner.getByLabel("Role", { exact: true }).selectOption(role);
  await owner.getByRole("button", { name: "Create invitation link" }).click();
  await guest.page.goto(await owner.getByLabel(/Invitation link for/).inputValue());
  await guest.page.getByRole("button", { name: "Join organization" }).click();
  await expect(guest.page).toHaveURL(`/org/${org}/team`);
}

test("upload files, refuse a fake one, then download", async ({ browser }) => {
  const { page } = await newPerson(browser);
  await createOrganization(page, unique("docs"));
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page.getByText("No documents yet")).toBeVisible();
  await createCollection(page, "Plans");
  await page.getByRole("link", { name: "Plans" }).click();
  await expect(page.getByLabel("Collection", { exact: true })).toHaveValue(/.+/);

  const sentToStorage: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "PUT") sentToStorage.push(new URL(request.url()).origin);
  });
  await page
    .getByLabel("Files to upload")
    .setInputFiles([pdf("Roadmap.pdf"), pdf("fake.pdf", "<script>alert(1)</script>")]);
  const uploads = page.getByRole("list", { name: "Uploads" });
  await expect(uploads.getByRole("listitem").filter({ hasText: "Roadmap.pdf" })).toContainText("Uploaded");
  await expect(uploads.getByRole("listitem").filter({ hasText: "fake.pdf" })).toContainText(
    "contents don't match its type",
  );
  await expect(uploads.getByRole("button", { name: /again/ })).toHaveCount(0);
  expect(new Set(sentToStorage)).toEqual(new Set(["http://localhost:8333"]));

  await page.reload();
  const table = page.getByRole("table", { name: "Documents" });
  await expect(table.getByRole("row", { name: /Roadmap/ })).toBeVisible();
  await expect(table).not.toContainText("fake");

  await table.getByRole("link", { name: "Roadmap" }).click();
  await expect(page.getByRole("heading", { name: "Roadmap" })).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("Roadmap.pdf");
  expect(await readFile(await download.path(), "utf8")).toBe("%PDF-1.7\nhello");
});

test("an interrupted upload can be tried again", async ({ browser }) => {
  const { page } = await newPerson(browser);
  await createOrganization(page, unique("retry"));
  await createCollection(page, "Plans");
  await page.getByRole("link", { name: "Documents" }).click();
  await page.route("http://localhost:8333/**", (route) => route.abort(), { times: 1 });
  await page.getByLabel("Files to upload").setInputFiles(pdf("Budget.pdf"));
  await expect(page.getByText("The upload was interrupted")).toBeVisible();
  await page.getByRole("button", { name: "Try Budget.pdf again" }).click();
  await expect(page.getByRole("list", { name: "Uploads" })).toContainText("Uploaded");
  await expect(page.getByRole("table").getByRole("link", { name: "Budget" })).toHaveCount(1);
});

test("a private collection stays hidden until access is given", async ({ browser }) => {
  const owner = await newPerson(browser);
  const org = unique("private");
  await createOrganization(owner.page, org);
  const member = await newPerson(browser);
  await join(owner.page, member, org, "member");
  const viewer = await newPerson(browser);
  await join(owner.page, viewer, org, "viewer");

  await createCollection(member.page, "Salaries", "private");
  await member.page.getByRole("link", { name: "Salaries" }).click();
  await member.page.getByLabel("Files to upload").setInputFiles(pdf("Pay.pdf"));
  await expect(member.page.getByRole("list", { name: "Uploads" })).toContainText("Uploaded");
  await member.page.getByRole("table").getByRole("link", { name: "Pay" }).click();
  await expect(member.page.getByRole("heading", { name: "Pay" })).toBeVisible();
  const address = member.page.url();

  for (const { page } of [owner, viewer]) {
    await page.goto(address);
    await expect(page.getByRole("heading", { name: "Document not found" })).toBeVisible();
    await page.getByRole("link", { name: "Documents", exact: true }).click();
    await expect(page.getByText("No documents yet")).toBeVisible();
  }
  await viewer.page.getByRole("link", { name: "Knowledge Base" }).click();
  await expect(viewer.page.getByText("Collections you can read")).toBeVisible();
  await expect(viewer.page.getByText("Salaries")).toHaveCount(0);

  // The owner sees that it exists, and has to let themselves in.
  await owner.page.getByRole("link", { name: "Knowledge Base" }).click();
  await owner.page.getByRole("button", { name: "Give me access to Salaries" }).click();
  await owner.page.getByRole("button", { name: "Give me access", exact: true }).click();
  await expect(owner.page.getByRole("list", { name: "Collections" })).toContainText("Salaries");
  await owner.page.goto(address);
  await expect(owner.page.getByRole("heading", { name: "Pay" })).toBeVisible();

  // The member lets the viewer in, then out again.
  await member.page.getByRole("link", { name: "Knowledge Base" }).click();
  await member.page.getByRole("button", { name: "Manage access to Salaries" }).click();
  await member.page.getByLabel("Person").selectOption({ label: viewer.email });
  await member.page.getByRole("button", { name: "Add", exact: true }).click();
  const people = member.page.getByRole("list", { name: "People with access" });
  await expect(people).toContainText(viewer.email);
  await viewer.page.goto(address);
  await expect(viewer.page.getByRole("heading", { name: "Pay" })).toBeVisible();
  await expect(viewer.page.getByRole("button", { name: "Choose files" })).toHaveCount(0);
  await member.page.getByRole("button", { name: `Remove access for ${viewer.email}` }).click();
  await expect(people).not.toContainText(viewer.email);
  await viewer.page.reload();
  await expect(viewer.page.getByRole("heading", { name: "Document not found" })).toBeVisible();
});

test("a document becomes ready by itself, and a broken one says why", async ({ browser }) => {
  const { page } = await newPerson(browser);
  await createOrganization(page, unique("ready"));
  await createCollection(page, "Plans");
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByLabel("Files to upload").setInputFiles([
    { name: "Leave.md", mimeType: "text/markdown", buffer: Buffer.from("# Leave\n\nTwenty days a year.") },
    pdf("Broken.pdf"),
  ]);
  const table = page.getByRole("table", { name: "Documents" });
  // No reload: the page follows the worker.
  await expect(table.getByRole("row", { name: /Leave/ })).toContainText("Ready", { timeout: 20_000 });
  const broken = table.getByRole("row", { name: /Broken/ });
  await expect(broken).toContainText("Failed", { timeout: 20_000 });
  await expect(broken).toContainText("This file is damaged");
  await table.getByRole("link", { name: "Leave" }).click();
  await expect(page.getByRole("list", { name: "Versions" })).toContainText("Version 1 (active)");
});

test("a failure on our side can be tried again", async ({ browser }) => {
  const { page } = await newPerson(browser);
  await createOrganization(page, unique("again"));
  await createCollection(page, "Plans");
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByLabel("Files to upload").setInputFiles({
    name: "Leave.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("# Leave\n\nTwenty days a year."),
  });
  const table = page.getByRole("table", { name: "Documents" });
  await expect(table.getByRole("row", { name: /Leave/ })).toContainText("Ready", { timeout: 20_000 });

  // The worker can't be made to fail from here, so the page is shown a failure and then recovers.
  let retried = false;
  await page.route(/\/documents\/[0-9a-f-]{36}$/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    if (!retried) {
      Object.assign(body.latest_version, { status: "failed", error_code: "embedding_unavailable" });
    }
    await route.fulfill({ response, json: body });
  });
  await page.route(/\/jobs\/[0-9a-f-]{36}\/retry$/, (route) => {
    retried = true;
    return route.fulfill({ status: 202, json: {} });
  });
  await table.getByRole("link", { name: "Leave" }).click();
  await expect(page.getByText("went wrong on our side")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("status")).toContainText("Ready");
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
  expect(retried).toBe(true);
});
