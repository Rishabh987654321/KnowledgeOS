import { notFound, redirect } from "next/navigation";
import { WorkspaceShell } from "@/features/workspace/workspace-shell";
import { ApiError, type Schemas, type Workspace } from "@/lib/api/client";
import { serverApi } from "@/lib/api/server";

export default async function WorkspaceLayout({ params, children }: LayoutProps<"/org/[slug]">) {
  const { slug } = await params;
  let workspace: Workspace;
  let me: Schemas["MeOut"];
  try {
    [workspace, me] = await Promise.all([
      serverApi<Workspace>(`/orgs/${encodeURIComponent(slug)}`),
      serverApi<Schemas["MeOut"]>("/auth/me"),
    ]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    if (error instanceof ApiError && error.status === 401) redirect("/login");
    throw error;
  }
  // The key drops all state and cached data when the user or organization changes, so nothing
  // from one can show in another.
  return (
    <WorkspaceShell key={`${me.id}/${workspace.slug}`} workspace={workspace} me={me}>
      {children}
    </WorkspaceShell>
  );
}
