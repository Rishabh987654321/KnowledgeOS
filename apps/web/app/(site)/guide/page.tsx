import type { Metadata } from "next";
import Link from "next/link";
import { failureReason } from "@/features/documents/failure";
import { STATUSES } from "@/features/documents/statuses";
import { LIMITS } from "@/features/site/limits";
import { Article, type Topic } from "@/features/site/parts";

export const metadata: Metadata = {
  title: "Guide | KnowledgeOS",
  description: "How to set up an organization, upload documents, ask questions and check answers.",
};

const STATUS_HELP = [
  ["pending_upload", "The file is on its way. Keep the page open."],
  ["queued", "It arrived and is waiting for its turn."],
  ["processing", "It is being read and made searchable. You can leave the page."],
  ["ready", "You can ask questions about it."],
  ["failed", "It couldn't be read. Open the document to see why."],
] as const;

const PROBLEMS = [
  ["A PDF of scanned pages", "scanned_pdf_unsupported"],
  ["A file with a password", "encrypted_file"],
  ["A damaged file", "damaged_file"],
  ["An empty file", "empty_document"],
  ["A very long document", "document_too_long"],
];

const TOPICS: Topic[] = [
  {
    id: "start",
    title: "Get started",
    content: (
      <>
        <p>
          <strong>If someone invited you,</strong> open their link and sign up or log in with the
          email address they invited. You then land in their organization.
        </p>
        <p>
          <strong>If you are the first one,</strong> sign up, confirm your email address and create
          an organization. You become its owner.
        </p>
        <p>
          The online demo is by invitation, so signing up asks for a code. The person who told you
          about the demo has it.
        </p>
        <p>The dashboard opens first. It shows your documents by status and what needs attention.</p>
      </>
    ),
  },
  {
    id: "documents",
    title: "Add documents",
    content: (
      <>
        <ol>
          <li>
            In <strong>Knowledge Base</strong>, create a collection. Choose whether everyone in the
            organization can see it, or only people you add.
          </li>
          <li>
            In <strong>Documents</strong>, choose the collection and drop your files. You can add PDF,
            Word (.docx), Excel (.xlsx), TXT and Markdown files, up to {LIMITS.fileMegabytes} MB each.
          </li>
          <li>Wait until the document says Ready.</li>
        </ol>
        <dl className="divide-y rounded-xl border">
          {STATUS_HELP.map(([status, text]) => {
            const { icon: Icon, label, tone } = STATUSES[status];
            return (
              <div key={status} className="grid gap-1 p-3 text-sm sm:grid-cols-[8rem_1fr]">
                <dt className={`flex items-center gap-2 ${tone}`}>
                  <Icon size={16} strokeWidth={1.5} aria-hidden /> {label}
                </dt>
                <dd>{text}</dd>
              </div>
            );
          })}
        </dl>
        <p>Viewers can&apos;t add documents. Ask an owner or admin to change your role if you need to.</p>
      </>
    ),
  },
  {
    id: "asking",
    title: "Ask a question",
    content: (
      <>
        <p>
          Open <strong>AI Chat</strong>, choose one collection or all of them, and type your question.
          Enter sends it. Shift and Enter start a new line.
        </p>
        <ul>
          <li>Name the thing you mean: “warranty on the P200 pump” works better than “warranty”.</li>
          <li>Ask one thing at a time. A follow-up question can build on the one before it.</li>
          <li>Start a new chat for a new subject.</li>
        </ul>
        <p>
          With <strong>Ctrl K</strong>, or <strong>⌘K</strong> on a Mac, you can jump to any page,
          document or chat. The box above your chats searches what was said in them.
        </p>
        <p>
          You can stop an answer while it is being written. Each person can ask{" "}
          {LIMITS.questionsPerPerson} questions a day in an organization, and everyone in it together{" "}
          {LIMITS.questionsPerOrganization}.
        </p>
      </>
    ),
  },
  {
    id: "checking",
    title: "Check an answer",
    content: (
      <>
        <p>
          The amber numbers are sources. Open one to see the passage highlighted in its section, with
          the page number if the file has pages. From there you can open or download the document.
        </p>
        <ul>
          <li>
            <strong>“Some of this answer isn&apos;t linked to a source.”</strong> Check that part
            yourself before you rely on it.
          </li>
          <li>
            <strong>“Your documents don&apos;t answer this.”</strong> Try other words or another
            collection, or upload a document about it.
          </li>
          <li>
            <strong>“This is from an older version.”</strong> The document was replaced after the
            answer was written. Ask again to use the new one.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: "changing",
    title: "Replace or delete a document",
    content: (
      <>
        <p>Open the document from the list.</p>
        <ul>
          <li>
            <strong>Replace</strong> uploads a new version. The old one keeps answering until the new
            one is ready, and stays in use if the new one fails.
          </li>
          <li>
            <strong>Reindex</strong> reads the same file again. You rarely need it.
          </li>
          <li>
            <strong>Delete</strong> removes the document and all its versions for good. Answers
            already written stay in people&apos;s chats.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: "people",
    title: "Invite people",
    content: (
      <>
        <p>
          Owners and admins can invite people in <strong>Team</strong>. Enter an email address, choose
          a role and send the person the link yourself. It works once and for 7 days, and only for
          that address.
        </p>
        <ul>
          <li>
            <strong>Viewer:</strong> asks questions and reads documents.
          </li>
          <li>
            <strong>Member:</strong> also uploads documents and creates collections.
          </li>
          <li>
            <strong>Admin:</strong> also manages people and settings, and sees usage.
          </li>
          <li>
            <strong>Owner:</strong> also decides who else is an owner.
          </li>
        </ul>
        <p>
          A role doesn&apos;t open private collections. Someone who manages the collection adds
          people to it in <strong>Knowledge Base</strong>.
        </p>
      </>
    ),
  },
  {
    id: "problems",
    title: "When a file fails",
    content: (
      <dl className="divide-y rounded-xl border">
        {PROBLEMS.map(([problem, code]) => (
          <div key={code} className="grid gap-1 p-3 text-sm sm:grid-cols-[12rem_1fr]">
            <dt className="font-medium">{problem}</dt>
            <dd>{failureReason(code)}</dd>
          </div>
        ))}
        <div className="grid gap-1 p-3 text-sm sm:grid-cols-[12rem_1fr]">
          <dt className="font-medium">Anything else</dt>
          <dd>
            Open the document and choose Try again. If it keeps failing, look at the{" "}
            <Link href="/status">system status</Link>.
          </dd>
        </div>
      </dl>
    ),
  },
];

export default function GuidePage() {
  return (
    <Article
      title="Guide"
      intro="How to set up your organization, add documents, ask questions and check the answers."
      topics={TOPICS}
    />
  );
}
