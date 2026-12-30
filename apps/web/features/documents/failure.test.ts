import { expect, test } from "vitest";
import { canTryAgain, failureReason } from "./failure";

test("a problem with the file is explained, and trying again isn't offered", () => {
  expect(failureReason("encrypted_file")).toContain("password");
  expect(canTryAgain("encrypted_file")).toBe(false);
});

test.each(["internal_error", "embedding_unavailable", "something_new", null])(
  "%s is our problem: no bare code, and it can be tried again",
  (code) => {
    expect(failureReason(code)).toContain("went wrong on our side");
    expect(canTryAgain(code)).toBe(true);
  },
);
