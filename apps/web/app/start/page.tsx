import { redirect } from "next/navigation";
import type { Schemas } from "@/lib/api/client";
import { serverApi } from "@/lib/api/server";
import { workspacePath } from "@/lib/workspace-address";

/** Where people land after logging in: their organization, or creating their first one. */
export default async function StartPage() {
  const me = await serverApi<Schemas["MeOut"]>("/auth/me");
  const first = me.memberships[0];
  redirect(first ? workspacePath(first.slug) : "/onboarding");
}
