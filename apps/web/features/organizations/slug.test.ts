import { expect, it } from "vitest";
import { slugFrom, SLUG_PATTERN } from "./slug";

it.each([
  ["Acme Ltd", "acme-ltd"],
  ["  Café & Co.  ", "cafe-co"],
  ["---", ""],
  ["a".repeat(39) + " b", "a".repeat(39)],
])("suggests an address for %j", (name, slug) => {
  expect(slugFrom(name)).toBe(slug);
});

it.each(["ab", "-abc", "abc-", "Abc", "a".repeat(41)])("rejects %s", (slug) => {
  expect(SLUG_PATTERN.test(slug)).toBe(false);
});
