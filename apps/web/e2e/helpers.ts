import { expect, type Browser, type Page } from "@playwright/test";
import { AUTH } from "../playwright.config";

export const PASSWORD = "correct horse battery";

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
  const page = await (await browser.newContext()).newPage();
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
