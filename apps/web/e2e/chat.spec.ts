import { expect, test, type Browser, type Page } from "@playwright/test";
import { createCollection, createOrganization, join, newPerson, unique } from "./helpers";

const QUESTION = "How many days of annual leave do employees receive?";
const FACT = "Employees receive twenty days of annual leave.";

/** Someone whose organization has one short document, on the chat page. */
async function reader(browser: Browser, visibility: "org" | "private" = "org") {
  const { page } = await newPerson(browser);
  const org = unique("chat");
  await createOrganization(page, org);
  await createCollection(page, "Rules", visibility);
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByLabel("Files to upload").setInputFiles({
    name: "Leave.md",
    mimeType: "text/markdown",
    buffer: Buffer.from(`# Annual leave\n\nThis section is about time off.\n\n${FACT}`),
  });
  const row = page.getByRole("table", { name: "Documents" }).getByRole("row", { name: /Leave/ });
  await expect(row).toContainText("Ready", { timeout: 20_000 });
  await page.getByRole("link", { name: "AI Chat" }).click();
  await expect(page.getByRole("heading", { name: "Ask about your documents" })).toBeVisible();
  return { page, org };
}

const box = (page: Page) => page.getByLabel("Your question");
const chats = (page: Page) => page.getByRole("navigation", { name: "Chats" });

async function ask(page: Page, question: string) {
  await box(page).fill(question);
  await box(page).press("Enter");
}

test("ask, check the source, come back later, rename and delete", async ({ browser }) => {
  const { page } = await reader(browser);
  await box(page).fill("line one");
  await box(page).press("Shift+Enter");
  await expect(box(page)).toHaveValue("line one\n");

  await ask(page, QUESTION);
  await expect(page.getByRole("list", { name: "Sources" })).toContainText("Leave");
  await expect(page.getByRole("status").filter({ hasText: "Answer ready" })).toHaveCount(1);
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);
  await expect(box(page)).toHaveValue("");

  await page.getByRole("button", { name: /^Source 1:/ }).first().click();
  const panel = page.getByRole("dialog");
  await expect(panel.locator("mark")).toContainText(FACT);
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    panel.getByRole("button", { name: "Download file" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("Leave.md");
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);

  await page.reload();
  await expect(page.getByRole("heading", { name: QUESTION })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Source 1:/ }).first()).toBeVisible();

  await page.getByRole("button", { name: "Rename" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Time off");
  await page.getByRole("button", { name: "Save name" }).click();
  await expect(chats(page)).toContainText("Time off");

  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.getByRole("heading", { name: "Ask about your documents" })).toBeVisible();
  await chats(page).getByRole("link", { name: "Time off" }).click();
  await page.getByRole("button", { name: "Delete chat" }).click();
  await page.getByRole("dialog").or(page.getByRole("alertdialog")).getByRole("button", { name: "Delete chat" }).click();
  await expect(page.getByRole("heading", { name: "Ask about your documents" })).toBeVisible();
  await expect(chats(page)).not.toContainText("Time off");
});

test("words appear as they are written, and Stop keeps them", async ({ browser }) => {
  const { page } = await reader(browser);
  await ask(page, `write slowly: ${QUESTION}`);
  await expect(page.getByText("Sentence number 3 ")).toBeVisible();
  await expect(page.getByText("Sentence number 200")).toHaveCount(0);
  // The next question can be typed meanwhile.
  await box(page).fill("My next question");
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText("This answer was stopped before it was finished.")).toBeVisible();
  await expect(page.getByText("Sentence number 3 ")).toBeVisible();
  await expect(box(page)).toHaveValue("My next question");
  await page.reload();
  await expect(page.getByText("This answer was stopped before it was finished.")).toBeVisible();
  await expect(page.getByText("Sentence number 200")).toHaveCount(0);
});

test("closing the tab stops the answer", async ({ browser }) => {
  const { page } = await reader(browser);
  await ask(page, `write slowly: ${QUESTION}`);
  await expect(page.getByText("Sentence number 3 ")).toBeVisible();
  const address = page.url();
  const second = await page.context().newPage();
  await page.close();
  await second.goto(address);
  // It would take over 10 seconds to finish by itself.
  await expect(second.getByText("This answer was stopped before it was finished.")).toBeVisible({
    timeout: 6_000,
  });
});

test("a long answer doesn't pull back a reader who scrolled up", async ({ browser }) => {
  const { page } = await reader(browser);
  await page.setViewportSize({ width: 390, height: 600 });
  await ask(page, `write slowly: ${QUESTION}`);
  await expect(page.getByText("Sentence number 60 ")).toBeInViewport({ timeout: 15_000 });
  const heading = page.getByRole("heading", { name: /write slowly/ });
  await expect(heading).not.toBeInViewport();
  await page.getByText("Sentence number 60 ").hover();
  await page.mouse.wheel(0, -5000);
  await expect(heading).toBeInViewport();
  await expect(page.getByText("Sentence number 90 ")).toHaveCount(1, { timeout: 15_000 });
  await expect(heading).toBeInViewport();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(overflow).toBe(0);
});

test("a failure keeps the text and offers another try", async ({ browser }) => {
  const { page } = await reader(browser);
  await ask(page, `break midway: ${QUESTION}`);
  await expect(page.getByText("This answer is incomplete.")).toBeVisible();
  await expect(page.getByText("This is the first half")).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "stopped responding" })).toHaveCount(0);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("This answer is incomplete.")).toBeVisible();
  await expect(page.getByRole("heading", { name: /break midway/ })).toHaveCount(1);

  await ask(page, `act busy: ${QUESTION}`);
  await expect(page.getByRole("alert").filter({ hasText: "busy or used up" })).toContainText(
    "Try again in about a minute",
  );
});

test("a question that can't be sent is given back", async ({ browser }) => {
  const { page } = await reader(browser);
  await page.route("**/messages/stream", (route) => route.abort(), { times: 1 });
  await ask(page, QUESTION);
  await expect(page.getByRole("alert").filter({ hasText: "Can't reach the server" })).toBeVisible();
  await expect(box(page)).toHaveValue(QUESTION);

  for (let count = 0; count < 10; count++) {
    await ask(page, `${QUESTION} ${count}`);
    await expect(page.getByRole("list", { name: "Sources" })).toHaveCount(count + 1);
    await expect(page.getByRole("button", { name: "Send" })).toBeVisible();
  }
  await ask(page, "One more?");
  await expect(page.getByRole("alert").filter({ hasText: "10 questions" })).toContainText(
    "Your documents still work",
  );
  await expect(box(page)).toHaveValue("One more?");
});

test("losing access closes the source, and nobody else sees the chat", async ({ browser }) => {
  const { page: owner, org } = await reader(browser, "private");
  const guest = await newPerson(browser);
  await join(owner, guest, org, "viewer");
  await owner.goto(`/org/${org}/knowledge`); // the invitation is still open on this page
  await owner.getByRole("button", { name: "Manage access to Rules" }).click();
  await owner.getByLabel("Person").selectOption({ label: guest.email });
  await owner.getByRole("button", { name: "Add", exact: true }).click();
  await expect(owner.getByRole("list", { name: "People with access" })).toContainText(guest.email);

  await guest.page.getByRole("link", { name: "AI Chat" }).click();
  await ask(guest.page, QUESTION);
  await expect(guest.page.getByRole("list", { name: "Sources" })).toContainText("Leave");
  // Send returns once the saved answer has loaded. A reload after that would hide the source.
  await expect(guest.page.getByRole("button", { name: "Send" })).toBeVisible();

  await owner.getByRole("button", { name: `Remove access for ${guest.email}` }).click();
  await expect(owner.getByRole("list", { name: "People with access" })).not.toContainText(guest.email);
  // The page still shows the source, so opening it has to check again.
  await guest.page.getByRole("button", { name: /^Source 1:/ }).first().click();
  await expect(guest.page.getByRole("dialog")).toContainText("no longer available to you");
  await guest.page.reload();
  await expect(guest.page.getByRole("list", { name: "Sources" })).toContainText(
    "This source is no longer available to you",
  );

  await owner.goto(guest.page.url());
  await expect(owner.getByRole("heading", { name: "Chat not found" })).toBeVisible();
});
