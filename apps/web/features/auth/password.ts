import type { AuthError } from "@supabase/supabase-js";

export const MIN_PASSWORD = 10;

const MESSAGES: Record<string, string> = {
  invalid_credentials: "That email and password don't match. Try again or reset your password.",
  email_not_confirmed: "Confirm your email first. We sent you a link when you signed up.",
  weak_password: "Choose a stronger password.",
  same_password: "Choose a password you haven't used here before.",
  signup_disabled: "New accounts are by invitation only right now.",
  email_address_invalid: "Check that email address and try again.",
  email_address_not_authorized: "We can't send email to that address yet. Contact support.",
  over_email_send_rate_limit: "Too many emails were sent. Wait a while, then try again.",
  over_request_rate_limit: "Too many attempts. Wait a few minutes, then try again.",
};

export function explain(error: AuthError | null): string {
  return MESSAGES[error?.code ?? ""] ?? "That didn't work. Try again in a moment.";
}

export function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}
