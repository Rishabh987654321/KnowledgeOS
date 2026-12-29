import { redirect } from "next/navigation";

/** Becomes the dashboard once there are documents to show (phase 3). */
export default async function WorkspacePage({ params }: PageProps<"/org/[slug]">) {
  redirect(`/org/${(await params).slug}/team`);
}
