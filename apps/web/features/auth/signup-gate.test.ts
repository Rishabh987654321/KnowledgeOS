import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { maySignUp, signupGate } from "./signup-gate";

const CODE = "northwind-testers-2027";

beforeEach(() => {
  for (const name of ["API_INTERNAL_URL", "STORAGE_URL", "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY"]) {
    vi.stubEnv(name, "http://unused");
  }
  vi.stubEnv("APP_URL", "https://demo.test");
  vi.stubEnv("SIGNUP_CODE", "");
});
afterEach(() => vi.unstubAllEnvs());

it("is open on this computer when no code is set", () => {
  vi.stubEnv("APP_URL", "http://localhost:3000");
  expect(signupGate()).toBe("open");
  expect(maySignUp("")).toBe(true);
});

it("lets nobody sign up on a hosted copy without a code", () => {
  expect(signupGate()).toBe("closed");
  expect(maySignUp("")).toBe(false);
  expect(maySignUp(CODE)).toBe(false);
});

it("accepts only the right code", () => {
  vi.stubEnv("SIGNUP_CODE", CODE);
  expect(signupGate()).toBe("code");
  expect(maySignUp(` ${CODE} `)).toBe(true);
  for (const wrong of ["", "northwind", CODE.toUpperCase(), `${CODE}x`]) expect(maySignUp(wrong)).toBe(false);
});

it("refuses a code that could be guessed", () => {
  vi.stubEnv("SIGNUP_CODE", "short");
  expect(() => maySignUp("short")).toThrow("SIGNUP_CODE");
});
