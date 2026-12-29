import { finishEmailLink } from "@/features/auth/callback";

/** Opened on another device there is no session, but the address is confirmed all the same. */
export function GET(request: Request) {
  return finishEmailLink(request, "/start", "/login?notice=confirm");
}
