import { expect, test as base, type Browser, type BrowserContext, type Page } from "@playwright/test";
import { AUTH } from "../playwright.config";

export const PASSWORD = "correct horse battery";

/** What the content policy blocked in the current test. */
export const blocked: string[] = [];

async function watch(context: BrowserContext) {
  await context.exposeFunction("reportBlocked", (what: string) => blocked.push(what));
  await context.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      const report = (window as unknown as { reportBlocked: (what: string) => void }).reportBlocked;
      report(`${event.effectiveDirective} ${event.blockedURI} ${event.sourceFile}:${event.lineNumber}`);
    });
  });
}

/** Every browser test also proves that the content policy blocks nothing the app needs. */
export const test = base.extend<{ policy: void }>({
  context: async ({ context }, provide) => {
    await watch(context);
    await provide(context);
  },
  policy: [
    async ({}, provide) => {
      blocked.length = 0;
      await provide();
      expect(blocked).toEqual([]);
    },
    { auto: true },
  ],
});

export function unique(prefix: string): string {
  return `${prefix}-${crypto.randomUUID().slice(0, 8)}`;
}

export async function openEmailedLink(page: Page, email: string) {
  const response = await page.request.get(`${AUTH}/auth/v1/test/mail?email=${email}`);
  const { link } = await response.json();
  expect(link).toBeTruthy();
  await page.goto(link);
}

/** A new person in their own browser, signed up and confirmed. */
export async function newPerson(browser: Browser, email = `${unique("p")}@people.test`) {
  const context = await browser.newContext();
  await watch(context);
  const page = await context.newPage();
  await page.goto("/signup");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("New password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  await openEmailedLink(page, email);
  await expect(page).toHaveURL("/onboarding");
  return { page, email };
}

export async function createOrganization(page: Page, name: string) {
  await page.getByLabel("Organization name").fill(name);
  await expect(page.getByText("is available")).toBeVisible();
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page).toHaveURL(`/org/${name}/team`);
}

export async function logIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
}

export async function createCollection(page: Page, name: string, visibility: "org" | "private" = "org") {
  await page.getByRole("link", { name: "Knowledge Base" }).click();
  await page.getByRole("button", { name: "New collection" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Who can see it").selectOption(visibility);
  await page.getByRole("button", { name: "Create collection" }).click();
  await expect(page.getByRole("list", { name: "Collections" })).toContainText(name);
}

export async function join(owner: Page, guest: { page: Page; email: string }, org: string, role: string) {
  await owner.goto(`/org/${org}/team`);
  await owner.getByRole("button", { name: "Invite someone" }).click();
  await owner.getByLabel("Email").fill(guest.email);
  await owner.getByLabel("Role", { exact: true }).selectOption(role);
  await owner.getByRole("button", { name: "Create invitation link" }).click();
  await guest.page.goto(await owner.getByLabel(/Invitation link for/).inputValue());
  await guest.page.getByRole("button", { name: "Join organization" }).click();
  await expect(guest.page).toHaveURL(`/org/${org}/team`);
}
