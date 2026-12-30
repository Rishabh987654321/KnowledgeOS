import { redirect } from "next/navigation";
import { workspacePath } from "@/lib/workspace-address";

/** Becomes the dashboard when that is built. */
export default async function WorkspacePage({ params }: PageProps<"/org/[slug]">) {
  redirect(workspacePath((await params).slug, "team"));
}
