import { expect } from "@playwright/test";
import { AUTH, DEMO } from "../playwright.config";
import { createOrganization, newPerson, test, unique } from "./helpers";

test("a visitor learns what it does, tries the example and can sign up", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("sources you can check");

  const example = page.getByRole("region", { name: "Example" });
  await expect(example.locator("mark")).toContainText("20 working days");
  await example.getByRole("button", { name: "Source 2: Leave policy 2026" }).click();
  await expect(example.locator("mark")).toContainText("31 March");
  await example.getByRole("button", { name: "Which laptop will I get?" }).click();
  await expect(example).toContainText("Your documents don't answer this.");
  await expect(example.locator("mark")).toHaveCount(0);

  await page.getByText("Can answers be wrong?").click();
  await expect(page.getByText("An AI model writes them")).toBeVisible();

  await page.getByRole("banner").getByRole("link", { name: "Sign up" }).click();
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
});

test("every link in the menu and footer leads somewhere", async ({ page }) => {
  await page.goto("/");
  const links = page.locator("header a, footer a");
  const targets = new Set(await links.evaluateAll((all) => all.map((a) => a.getAttribute("href")!)));
  expect(targets.size).toBeGreaterThan(10);
  for (const target of targets) {
    const response = await page.goto(target);
    if (response) expect(response.status(), target).toBe(200); // null: only the part after # changed
    const id = target.split("#")[1];
    if (id) await expect(page.locator(`[id="${id}"]`), target).toHaveCount(1);
  }
});

test("on a phone the menu opens, leads to a section and nothing is cut off", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  for (const path of ["/", "/guide", "/your-data", "/contact", "/privacy", "/terms", "/login"]) {
    await page.goto(path);
    const wider = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    expect(wider, path).toBeLessThanOrEqual(0);
  }
  await page.goto("/");
  const roles = page.getByRole("group", { name: "What each role can do" });
  expect(await roles.evaluate((box) => box.scrollWidth - box.clientWidth)).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("dialog").getByRole("link", { name: "Features" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(page.getByRole("heading", { name: "Everything it does" })).toBeInViewport();
});

test("someone who is logged in gets back to work from the home page and guide", async ({ browser }) => {
  const { page } = await newPerson(browser);
  const name = unique("home");
  await createOrganization(page, name);
  await page.getByRole("link", { name: "Guide" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Guide" })).toBeVisible();
  await expect(page.getByRole("banner").getByRole("link", { name: "Log in" })).toHaveCount(0);
  await page.getByRole("banner").getByRole("link", { name: "Open workspace" }).click();
  await expect(page).toHaveURL(`/org/${name}`);
});

test("a visitor can send a message, and keeps the text if it can't be sent", async ({ page }) => {
  await page.goto("/contact");
  await expect(page.getByRole("link", { name: /@gmail\.com/ })).toHaveAttribute("href", /^mailto:/);
  await page.getByLabel("Your name").fill("Mira Holt");
  await page.getByLabel("Email", { exact: true }).fill(`${unique("visitor")}@visitors.test`);
  await page.getByLabel("What is it about?").selectOption("problem");
  await page.getByLabel("Message").fill("The guide is not clear about versions.");
  await page.route("**/api/v1/contact", (route) => route.abort(), { times: 1 });
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("Can't reach the server");
  await expect(page.getByLabel("Message")).toHaveValue(/not clear about versions/);
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("heading", { name: "Message sent" })).toBeVisible();
});

test("a chosen theme is kept, also inside the app, and arrives with the page", async ({ browser }) => {
  const { page } = await newPerson(browser);
  const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const choose = async (name: string) => {
    await page.getByRole("button", { name: /^Theme/ }).click();
    await page.getByRole("menuitemradio", { name }).click();
  };
  await page.goto("/");
  expect(await background()).toBe("rgb(10, 10, 10)");
  await choose("Light");
  await expect.poll(background).toBe("rgb(255, 255, 255)");

  expect(await (await page.request.get("/login")).text()).toMatch(/<html[^>]*class="light /);
  await page.goto("/onboarding");
  await createOrganization(page, unique("theme"));
  expect(await background()).toBe("rgb(255, 255, 255)");

  await choose("Same as my device");
  await page.emulateMedia({ colorScheme: "dark" });
  await expect.poll(background).toBe("rgb(10, 10, 10)");
  await page.emulateMedia({ colorScheme: "light" });
  await expect.poll(background).toBe("rgb(255, 255, 255)");
});

test("someone who asked for less motion gets the finished example at once", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.getByRole("region", { name: "Example" }).scrollIntoViewIfNeeded();
  await expect(page.locator("mark")).toContainText("20 working days", { timeout: 500 });
  const moving = () =>
    page.evaluate(() => document.getAnimations().filter((one) => one.playState === "running").length);
  await expect.poll(moving).toBe(0);
});

test("the hosted demo asks for a code before it lets anyone sign up", async ({ browser }) => {
  const page = await (await browser.newContext({ baseURL: DEMO })).newPage();
  await page.goto("/signup");
  const email = `${unique("code")}@people.test`;
  const attempt = async (code: string) => {
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("New password").fill("correct horse battery");
    await page.getByLabel("Invitation code").fill(code);
    await page.getByRole("button", { name: "Sign up" }).click();
  };
  await attempt("wrong-code-entirely");
  await expect(page.getByRole("alert").filter({ hasText: "invitation code" })).toBeVisible();
  const mail = await page.request.get(`${AUTH}/auth/v1/test/mail?email=${email}`);
  expect((await mail.json()).link).toBeFalsy();
  await attempt("e2e-sign-up-code");
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
});
