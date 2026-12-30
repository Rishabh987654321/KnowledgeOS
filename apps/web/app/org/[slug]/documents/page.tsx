import { DocumentsPage } from "@/features/documents/documents-page";

export default async function Page({ searchParams }: PageProps<"/org/[slug]/documents">) {
  const { collection } = await searchParams;
  const initial = typeof collection === "string" ? collection : "";
  // The key makes a link to another collection start afresh.
  return <DocumentsPage key={initial} initialCollection={initial} />;
}
