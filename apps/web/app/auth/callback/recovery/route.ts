import { finishEmailLink } from "@/features/auth/callback";

export function GET(request: Request) {
  return finishEmailLink(request, "/reset-password", "/forgot-password?notice=expired");
}
