import { expect, it } from "vitest";
import { themeFrom } from "./theme";

it("accepts only known themes, because the cookie ends up as a class on the page", () => {
  expect(themeFrom("light")).toBe("light");
  expect(themeFrom("system")).toBe("system");
  expect(themeFrom(undefined)).toBe("dark");
  expect(themeFrom('light" onload="x')).toBe("dark");
});
