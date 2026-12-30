import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api/client";
import { failedAnswerText, problemText, whenText } from "./wording";

describe("whenText", () => {
  it("is as exact as it is useful", () => {
    const noon = new Date(2026, 0, 10, 12, 0);
    expect(whenText(30, noon)).toBe("in about a minute");
    expect(whenText(600, noon)).toBe("in about 10 minutes");
    expect(whenText(2 * 3600, noon)).toMatch(/^at /);
    expect(whenText(14 * 3600, noon)).toMatch(/^tomorrow at /);
  });
});

describe("problemText", () => {
  it("says whose limit it is, when it ends, and what still works", () => {
    const message = "You've asked today's 10 questions. More are available tomorrow.";
    const text = problemText(new ApiError(429, "quota_exceeded", message, undefined, 600));
    expect(text).toBe(
      "You've asked today's 10 questions. You can ask again in about 10 minutes. Your documents still work.",
    );
  });
});

describe("failedAnswerText", () => {
  it("only calls an answer incomplete if there is one", () => {
    expect(failedAnswerText("interrupted", true)).toContain("incomplete");
    expect(failedAnswerText("anything", false)).toBe("Something went wrong on our side.");
  });
});
