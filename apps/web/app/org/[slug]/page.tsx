import { redirect } from "next/navigation";

/** Becomes the dashboard when that is built. */
export default async function WorkspacePage({ params }: PageProps<"/org/[slug]">) {
  redirect(`/org/${(await params).slug}/team`);
}
