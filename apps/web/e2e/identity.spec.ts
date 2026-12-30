import { expect } from "@playwright/test";
import { createOrganization, logIn, newPerson, openEmailedLink, PASSWORD, test, unique } from "./helpers";

test("invite someone, change their role, then remove them", async ({ browser }) => {
  const owner = await newPerson(browser);
  const org = unique("acme");
  await createOrganization(owner.page, org);
  await owner.page.goto(`/org/${org}/team`);

  const guest = await newPerson(browser);
  const outsider = await newPerson(browser);
  await owner.page.getByRole("button", { name: "Invite someone" }).click();
  await owner.page.getByLabel("Email").fill(guest.email);
  await owner.page.getByLabel("Role", { exact: true }).selectOption("viewer");
  await owner.page.getByRole("button", { name: "Create invitation link" }).click();
  const link = await owner.page.getByLabel(/Invitation link for/).inputValue();
  await owner.page.keyboard.press("Escape");
  await expect(owner.page.getByRole("list", { name: "Pending invitations" })).toContainText(guest.email);

  // The link alone is not enough: it has to be the invited person.
  await outsider.page.goto(link);
  await outsider.page.getByRole("button", { name: "Join organization" }).click();
  await expect(outsider.page.getByText("sent to a different email")).toBeVisible();

  await guest.page.goto(link);
  await expect(guest.page).toHaveURL("/invite"); // the token has left the address bar
  await guest.page.getByRole("button", { name: "Join organization" }).click();
  await expect(guest.page).toHaveURL(`/org/${org}`);
  await guest.page.goto(`/org/${org}/team`);
  await expect(guest.page.getByRole("list", { name: "Members" })).toContainText(owner.email);
  await expect(guest.page.getByRole("button", { name: "Invite someone" })).toHaveCount(0);
  await expect(guest.page.getByRole("link", { name: "Settings" })).toHaveCount(0);

  await owner.page.reload();
  await owner.page.getByLabel(`Role for ${guest.email}`).selectOption("admin");
  await expect(owner.page.getByLabel(`Role for ${guest.email}`)).toHaveValue("admin");
  await expect(async () => {
    await guest.page.reload();
    await expect(guest.page.getByRole("link", { name: "Settings" })).toBeVisible({ timeout: 1000 });
  }).toPass();

  await owner.page.getByRole("button", { name: `Remove ${guest.email}` }).click();
  await owner.page.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(owner.page.getByRole("list", { name: "Members" })).not.toContainText(guest.email);

  // Removed people and strangers get the same answer as for an address that doesn't exist.
  for (const { page } of [guest, outsider]) {
    await page.goto(`/org/${org}/team`);
    await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
    await expect(page.getByText(owner.email)).toHaveCount(0);
  }
});

test("switch between organizations and rename one", async ({ browser }) => {
  const { page } = await newPerson(browser);
  const [first, second] = [unique("first"), unique("second")];
  await createOrganization(page, first);
  await page.getByRole("button", { name: /Switch organization/ }).click();
  await page.getByRole("menuitem", { name: "New organization" }).click();
  await createOrganization(page, second);
  await page.getByRole("button", { name: /Switch organization/ }).click();
  await page.getByRole("menuitem", { name: first }).click();
  await expect(page).toHaveURL(`/org/${first}`);

  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByLabel("Organization name").fill("Renamed Ltd");
  await page.getByRole("button", { name: "Save name" }).click();
  await expect(page.getByRole("button", { name: /Organization: Renamed Ltd/ })).toBeVisible();
});

test("a taken web address is refused before submitting", async ({ browser }) => {
  const one = await newPerson(browser);
  const org = unique("taken");
  await createOrganization(one.page, org);
  const two = await newPerson(browser);
  await two.page.getByLabel("Organization name").fill(org);
  await expect(two.page.getByText("already in use")).toBeVisible();
  await expect(two.page.getByRole("button", { name: "Create organization" })).toBeDisabled();
});

test("signed-out people are sent to log in, and scripts can't read the session", async ({
  browser,
}) => {
  const { page, email } = await newPerson(browser);
  const org = unique("cookies");
  await createOrganization(page, org);

  const session = (await page.context().cookies()).filter((c) => c.name.startsWith("kos-session"));
  expect(session.length).toBeGreaterThan(0);
  expect(session.every((c) => c.httpOnly && c.sameSite === "Lax")).toBe(true);
  expect(await page.evaluate(() => document.cookie)).toBe("");
  expect(await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).toBe("{}");

  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL("/login");
  await page.goto(`/org/${org}/team`);
  await expect(page).toHaveURL("/login");
  expect((await page.request.get("/api/v1/orgs")).status()).toBe(401);

  await logIn(page, email, "wrong password");
  await expect(page.getByText("don't match")).toBeVisible();
  await expect(page.getByLabel("Email")).toHaveValue(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL(`/org/${org}`);
});

test("reset a forgotten password", async ({ browser, page }) => {
  const { email } = await newPerson(browser);
  await page.goto("/forgot-password");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send reset link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  await openEmailedLink(page, email);
  await expect(page).toHaveURL("/reset-password");
  await page.getByLabel("New password").fill("a different password");
  await page.getByRole("button", { name: "Save password" }).click();
  await expect(page).toHaveURL("/onboarding");

  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL("/login");
  await logIn(page, email);
  await expect(page.getByText("don't match")).toBeVisible();
  await logIn(page, email, "a different password");
  await expect(page).toHaveURL("/onboarding");
});

test("a session outlives its access token", async ({ browser }) => {
  const { page } = await newPerson(browser, `${unique("short")}@people.test`);
  await page.waitForTimeout(6000);
  const org = unique("refreshed");
  await createOrganization(page, org);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
});

test("the menu works on a phone", async ({ browser }) => {
  const { page } = await newPerson(browser);
  const org = unique("mobile");
  await createOrganization(page, org);
  await page.setViewportSize({ width: 375, height: 700 });
  await expect(page.getByRole("link", { name: "Settings" })).toBeHidden();
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  expect(overflow).toBe(false);
});
