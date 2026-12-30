import { STATUSES } from "@/features/documents/statuses";
import { DocumentsPage } from "@/features/documents/documents-page";

export default async function Page({ searchParams }: PageProps<"/org/[slug]/documents">) {
  const { collection, status } = await searchParams;
  const initialCollection = typeof collection === "string" ? collection : "";
  const initialStatus = typeof status === "string" && status in STATUSES ? status : "";
  return (
    <DocumentsPage
      key={`${initialCollection} ${initialStatus}`} // a link to another filter starts afresh
      initialCollection={initialCollection}
      initialStatus={initialStatus}
    />
  );
}
