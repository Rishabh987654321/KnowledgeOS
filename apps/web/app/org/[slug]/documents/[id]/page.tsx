import { DocumentPage } from "@/features/documents/document-page";

export default async function Page({ params }: PageProps<"/org/[slug]/documents/[id]">) {
  return <DocumentPage id={(await params).id} />;
}
