import { createHash, timingSafeEqual } from "node:crypto";
import { serverEnv } from "@/lib/env";

const MIN_LENGTH = 12; // too many possibilities to guess

export type SignupGate = "open" | "code" | "closed";

/**
 * The demo is by invitation only, because uploads aren't checked for viruses: people need the code
 * from whoever runs it. A hosted copy without a code lets nobody sign up.
 */
export function signupGate(): SignupGate {
  const code = process.env.SIGNUP_CODE;
  if (code) {
    if (code.length < MIN_LENGTH) throw new Error(`SIGNUP_CODE needs ${MIN_LENGTH} characters or more`);
    return "code";
  }
  return serverEnv().APP_URL.startsWith("https://") ? "closed" : "open";
}

const digest = (text: string) => createHash("sha256").update(text).digest();

export function maySignUp(code: string): boolean {
  const gate = signupGate();
  if (gate !== "code") return gate === "open";
  return timingSafeEqual(digest(code.trim()), digest(process.env.SIGNUP_CODE!));
}
