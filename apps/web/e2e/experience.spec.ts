import { expect, type Browser, type Page } from "@playwright/test";
import { createCollection, createOrganization, join, logIn, newPerson, PASSWORD, test, unique } from "./helpers";

const FACT = "Employees receive twenty days of annual leave.";
const box = (page: Page) => page.getByLabel("Your question");
const chats = (page: Page) => page.getByRole("navigation", { name: "Chats" });
const message = (page: Page, text: string) => page.getByRole("dialog", { name: text });

async function reader(browser: Browser) {
  const person = await newPerson(browser);
  const { page } = person;
  const org = unique("help");
  await createOrganization(page, org);
  await createCollection(page, "Rules");
  await expect(message(page, "Collection created")).toBeVisible();
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByLabel("Files to upload").setInputFiles({
    name: "Handbook.md",
    mimeType: "text/markdown",
    buffer: Buffer.from(`# Annual leave\n\n${FACT}\n\n# Travel costs\n\nTrains are paid in full.`),
  });
  const row = page.getByRole("table", { name: "Documents" }).getByRole("row", { name: /Handbook/ });
  await expect(row).toContainText("Ready", { timeout: 20_000 });
  return { ...person, org };
}

test("take a suggestion, then copy and rate the answer", async ({ browser }) => {
  test.setTimeout(60_000);
  const { page, org } = await reader(browser);
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.getByRole("link", { name: "AI Chat" }).click();
  await expect(page.getByText("10 questions left today")).toBeVisible();
  await page.getByRole("list", { name: "Suggested questions" }).getByRole("button", { name: /Annual leave/ }).click();
  await expect(box(page)).toHaveValue("What does “Handbook” say about “Annual leave”?");
  await expect(box(page)).toBeFocused();
  await expect(page.getByRole("heading", { name: "Ask about your documents" })).toBeVisible(); // not sent
  await page.keyboard.press("Enter");

  await page.getByRole("button", { name: "Copy answer" }).click();
  await expect(message(page, "Answer copied")).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toContain("[1]");
  expect(copied).toMatch(/Sources:\n\[1\] Handbook/);
  expect(copied).not.toContain("[S");
  await expect(page.getByText("9 questions left today")).toBeVisible();

  const good = page.getByRole("button", { name: "Helpful", exact: true });
  const bad = page.getByRole("button", { name: "Not helpful" });
  await good.click();
  await expect(good).toHaveAttribute("aria-pressed", "true");
  await expect(bad).toBeEnabled();
  await bad.click();
  await expect(bad).toHaveAttribute("aria-pressed", "true");
  await expect(good).toHaveAttribute("aria-pressed", "false");
  await page.reload();
  await expect(bad).toHaveAttribute("aria-pressed", "true");
  await page.goto(`/org/${org}/usage`);
  await expect(page.getByText("1 not helpful")).toBeVisible();
});

test("a new chat after the first one is really new, and both can be searched", async ({ browser }) => {
  test.setTimeout(60_000);
  const { page } = await reader(browser);
  const ask = async (question: string) => {
    await box(page).fill(question);
    await box(page).press("Enter");
    await expect(page.getByRole("button", { name: "Copy answer" })).toBeVisible();
  };
  await page.getByRole("link", { name: "AI Chat" }).click();
  await ask("How much annual leave do employees receive?");
  const first = page.url();
  await page.getByRole("link", { name: "AI Chat" }).click();
  await expect(page.getByRole("heading", { name: "Ask about your documents" })).toBeVisible();
  await ask("Are trains paid?");
  expect(page.url()).not.toBe(first);
  await expect(page.getByRole("heading", { name: /annual leave/ })).toHaveCount(0);

  await expect(chats(page).getByRole("link")).toHaveCount(2);
  const search = page.getByLabel("Search your chats");
  await search.fill("TWENTY DAYS"); // only in the answer
  await expect(chats(page).getByRole("link")).toHaveCount(1);
  await expect(chats(page)).toContainText("annual leave");
  await search.fill("submarine");
  await expect(chats(page)).toContainText("No chat has these words");
  await search.fill("");
  await expect(chats(page).getByRole("link")).toHaveCount(2);
});

test("quick search reaches pages, documents and chats with the keyboard", async ({ browser }) => {
  test.setTimeout(60_000);
  const { page, org } = await reader(browser);
  const open = async (text: string) => {
    await page.keyboard.press("ControlOrMeta+k");
    await expect(page.getByRole("combobox")).toBeFocused();
    await page.getByRole("combobox").fill(text);
  };
  await open("team");
  await expect(page.getByRole("option")).toHaveCount(1);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(`/org/${org}/team`);
  await expect(page.getByRole("combobox")).toHaveCount(0);

  await open("handb");
  await expect(page.getByRole("option", { name: "Handbook" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Handbook" })).toBeVisible();

  await open("");
  const options = page.getByRole("option");
  await expect(options.first()).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowDown");
  await expect(options.nth(1)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("ArrowUp");
  await expect(options.last()).toHaveAttribute("aria-selected", "true");
  await page.getByRole("combobox").fill("submarine");
  await expect(page.getByText("Nothing found")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("combobox")).toHaveCount(0);
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("combobox")).toBeFocused();
});

test("change the password with the current one", async ({ browser }) => {
  const { page, email } = await newPerson(browser);
  await page.getByRole("link", { name: "Account" }).click();
  await expect(page.getByRole("main")).toContainText(email);
  const change = async (current: string, next: string) => {
    await page.getByLabel("Current password").fill(current);
    await page.getByLabel("New password").fill(next);
    await page.getByRole("button", { name: "Change password" }).click();
  };
  await change("not the password", "a brand new password");
  await expect(page.getByRole("main").getByRole("alert")).toContainText("isn't your current password");
  await change(PASSWORD, "a brand new password");
  await expect(message(page, "Password changed")).toBeVisible();
  const other = await (await browser.newContext()).newPage();
  await logIn(other, email);
  await expect(other.getByRole("alert").filter({ hasText: "don't match" })).toBeVisible();
  await logIn(other, email, "a brand new password");
  await expect(other).toHaveURL("/onboarding");
});

test("delete an account: hand over first, confirm with the password, and it is gone", async ({ browser }) => {
  test.setTimeout(60_000);
  const owner = await newPerson(browser);
  const guest = await newPerson(browser);
  const org = unique("bye");
  await createOrganization(owner.page, org);
  await join(owner.page, guest, org, "admin");
  await owner.page.goto("/account");
  await expect(owner.page.getByRole("button", { name: "Delete account" })).toHaveCount(0);
  await owner.page.getByRole("main").getByRole("link", { name: org }).click();
  await owner.page.getByRole("button", { name: `Make ${guest.email} the owner` }).click();
  await owner.page.getByRole("alertdialog").getByRole("button", { name: "Make owner" }).click();
  await expect(message(owner.page, "Ownership transferred")).toBeVisible();

  await owner.page.goto("/account");
  await owner.page.getByRole("button", { name: "Delete account" }).click();
  const dialog = owner.page.getByRole("dialog", { name: "Delete your account?" });
  await expect(dialog).toContainText(`${org}: you leave`);
  await dialog.getByLabel("Your password").fill("not the password");
  await dialog.getByRole("button", { name: "Delete my account" }).click();
  await expect(dialog.getByRole("alert")).toContainText("isn't your current password");
  await dialog.getByLabel("Your password").fill(PASSWORD);
  await dialog.getByRole("button", { name: "Delete my account" }).click();
  await expect(owner.page.getByRole("heading", { name: "Your account was deleted" })).toBeVisible();
  await owner.page.goto("/account");
  await expect(owner.page).toHaveURL("/login");
  await logIn(owner.page, owner.email);
  await expect(owner.page.getByRole("alert").filter({ hasText: "don't match" })).toBeVisible();

  // Now the last person leaves, and the organization goes too.
  await guest.page.goto(`/org/${org}/team`);
  await expect(guest.page.getByRole("list", { name: "Members" }).getByRole("listitem")).toHaveCount(1);
  await guest.page.goto("/account");
  await guest.page.getByRole("button", { name: "Delete account" }).click();
  await expect(guest.page.getByRole("dialog")).toContainText(`${org}: deleted with all its documents`);
});

test("only the messages scroll in a long chat, never the whole page", async ({ browser }) => {
  test.setTimeout(60_000);
  const { page } = await reader(browser);
  await page.getByRole("link", { name: "AI Chat" }).click();
  for (let count = 1; count <= 5; count++) {
    await box(page).fill(`How much annual leave do employees receive? ${"Please explain. ".repeat(20)}`);
    await box(page).press("Enter");
    await expect(page.getByRole("button", { name: "Copy answer" })).toHaveCount(count);
  }
  for (const height of [720, 480]) {
    await page.setViewportSize({ width: 1280, height });
    await page.getByRole("button", { name: "Copy answer" }).last().hover();
    for (let turn = 0; turn < 5; turn++) await page.mouse.wheel(0, 2000);
    await page.waitForTimeout(300);
    const size = await page.evaluate(() => ({
      scrolled: window.scrollY,
      tooTall: document.documentElement.scrollHeight - window.innerHeight,
    }));
    expect(size).toEqual({ scrolled: 0, tooTall: 0 });
    await expect(box(page)).toBeInViewport({ ratio: 1 });
    await expect(chats(page).getByRole("button", { name: "New chat" })).toBeInViewport({ ratio: 1 });
  }
});
