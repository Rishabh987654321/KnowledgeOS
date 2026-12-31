import {
  Activity,
  ArrowRight,
  Ban,
  Check,
  ChevronDown,
  FileStack,
  Files,
  Gauge,
  Library,
  ListChecks,
  Lock,
  MessagesSquare,
  Quote,
  ScanSearch,
  Trash2,
  UserPlus,
  Users,
  type LucideIcon,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import type { CSSProperties, ReactNode } from "react";
import { buttonVariants } from "@/components/ui/button";
import { Dots } from "@/features/site/dots";
import { Example } from "@/features/site/example";
import { LIMITS } from "@/features/site/limits";
import { Section } from "@/features/site/parts";
import { accessToken } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";

export const metadata: Metadata = {
  title: "KnowledgeOS | Answers from your documents, with sources you can check",
  description:
    "Upload your organization's documents and ask questions. Every answer links to the passage it came from, and uses only documents you are allowed to open.",
};

const STEPS = [
  {
    title: "Upload documents",
    text: "Add PDF, Word, Excel, text or Markdown files. KnowledgeOS reads them, splits them by section and makes them searchable.",
  },
  {
    title: "Ask in your own words",
    text: "It searches by meaning and by exact words, but only in documents you may open. An AI model then writes an answer from the best passages.",
  },
  {
    title: "Check the answer",
    text: "Numbers in the answer mark its sources. Open one to read the passage in its section, with the page number if the file has pages.",
  },
];

const FEATURES: { title: string; text: string; items: [LucideIcon, string, string][] }[] = [
  {
    title: "Answers you can check",
    text: "For anyone with a question.",
    items: [
      [Quote, "Numbered sources", "Click a number to see the passage highlighted in its section, or download the file."],
      [Ban, "Says when it doesn't know", "If your documents don't cover the question, it tells you. An answer without any source carries a warning."],
      [MessagesSquare, "Follow-up questions", "Ask “and for contractors?” and it understands what you were talking about. Your chats are saved, and only you can see them."],
      [ScanSearch, "Search where you want", "Ask across everything you can open, or only in one collection."],
    ],
  },
  {
    title: "Documents in order",
    text: "For the people who look after them.",
    items: [
      [Files, "Common file types", "PDF, Word (.docx), Excel (.xlsx), TXT and Markdown. Drop in several at once and follow each one."],
      [Library, "Collections", "Group documents by team or topic. Open a collection to the whole organization, or keep it private."],
      [FileStack, "Versions", "Replace a file and the old version keeps answering until the new one is ready. You can go back to an earlier version."],
      [ListChecks, "Clear status", "See whether a file is waiting, being read, ready or failed. If it failed, you see why and what to do."],
      [Trash2, "Real deletion", "Deleting removes the file, all its versions and everything searchable from it."],
    ],
  },
  {
    title: "Built for a team",
    text: "For owners and admins.",
    items: [
      [Users, "Separate organizations", "Each organization's documents, people and chats are kept apart. You can belong to several and switch between them."],
      [UserPlus, "Invitations and roles", "Invite people with a link that works once, for their email address only. Choose what each may do."],
      [Gauge, "Dashboard and usage", "See which documents need attention, and how many questions and documents are used, by day."],
      [Activity, "Activity log", "See who changed members, access and documents, and when."],
    ],
  },
];

const ROLES = ["Owner", "Admin", "Member", "Viewer"];
const PERMISSIONS: [string, number][] = [
  ["Ask questions and read documents they may open", 4],
  ["Upload documents and create collections", 3],
  ["Manage people, invitations and settings", 2],
  ["See usage and the activity log", 2],
  ["Transfer ownership", 1],
];

const QUESTIONS: [string, ReactNode][] = [
  [
    "Can anyone sign up?",
    "Not to the online demo. It is by invitation, because uploaded files are not checked for viruses yet. You need the code from the person who told you about it.",
  ],
  [
    "Can answers be wrong?",
    "Yes. An AI model writes them, and it can misread a passage, or the document itself can be out of date. That is why every answer shows its sources. Open them before you rely on an answer for something important.",
  ],
  [
    "Does it use anything besides our documents?",
    "It is told to answer only from the passages it finds in your documents, not from the internet or general knowledge. An answer that names no source carries a warning.",
  ],
  [
    "Can an admin read my private documents or chats?",
    "No other user can read your chats. Owners and admins can see the name of a private collection, but not open it. They can give themselves access, and that is written in the activity log.",
  ],
  [
    "Can it read scanned documents?",
    "Not yet. A scanned PDF is a picture of a page. Upload a version in which you can select the text.",
  ],
  [
    "Which AI models see our text?",
    <>
      Questions and passages are sent to models at Cloudflare and Groq.{" "}
      <Link href="/your-data" className="text-text underline underline-offset-4">
        See exactly what goes where
      </Link>
      .
    </>,
  ],
  [
    "How do I join my organization?",
    "Ask an owner or admin for an invitation link and the sign-up code, and sign up with the email address they invited. You don't need to create an organization yourself.",
  ],
];

const cta = "h-11 px-5 text-base";
const order = (place: number) => ({ "--i": place }) as CSSProperties;

export default async function HomePage() {
  const signedIn = (await accessToken()) !== null;
  const start = signedIn
    ? { href: "/start", label: "Open workspace" }
    : { href: "/signup", label: "Sign up" };
  return (
    <main className="mx-auto w-full max-w-6xl px-4 md:px-6">
      <div className="relative isolate py-14 md:py-20">
        <div className="absolute inset-y-0 left-1/2 -z-10 w-screen -translate-x-1/2">
          <Dots />
        </div>
        <h1 className="rise max-w-3xl text-[36px] leading-[1.1] font-medium tracking-[-0.02em] text-balance md:text-[52px]">
          Answers from your documents, with sources you can check
        </h1>
        <p style={order(1)} className="rise mt-5 max-w-2xl text-base leading-[1.6] text-text-muted">
          Upload your organization&apos;s handbooks, policies, manuals and spreadsheets, then ask
          questions about them. Each answer shows the passages it came from, and uses only documents
          you are allowed to open.
        </p>
        <div style={order(2)} className="rise mt-8 flex flex-wrap gap-3">
          <Link href={start.href} className={cn(buttonVariants(), cta)}>
            {start.label}
          </Link>
          <Link href="/guide" className={cn(buttonVariants({ variant: "outline" }), cta)}>
            Read the guide
          </Link>
        </div>
        <div style={order(3)} className="rise mt-14">
          <Example />
          <p className="mt-3 text-xs text-text-muted">
            These documents are made up. Select a number to see its source.
          </p>
        </div>
      </div>

      <Section id="how-it-works" title="From a file to an answer">
        <div aria-hidden className="mb-8 hidden h-px bg-border md:block">
          <div className="draw h-full bg-text" />
        </div>
        <ol className="grid gap-10 md:grid-cols-3 md:gap-8">
          {STEPS.map(({ title, text }, index) => (
            <li key={title} className="space-y-2">
              <p aria-hidden className="font-mono text-text-muted">
                {index + 1}
              </p>
              <h3 className="text-base font-medium">{title}</h3>
              <p className="leading-[1.6] text-text-muted">{text}</p>
            </li>
          ))}
        </ol>
      </Section>

      <Section id="features" title="Everything it does">
        <div className="space-y-14">
          {FEATURES.map((group) => (
            <div key={group.title} className="reveal grid gap-6 md:grid-cols-[1fr_2fr]">
              <div>
                <h3 className="text-xl font-medium">{group.title}</h3>
                <p className="mt-1 text-text-muted">{group.text}</p>
              </div>
              <ul className="grid gap-x-8 gap-y-8 sm:grid-cols-2">
                {group.items.map(([Icon, title, text]) => (
                  <li key={title} className="group flex gap-4">
                    <Icon size={20} strokeWidth={1.5} aria-hidden
                      className="mt-0.5 shrink-0 text-text-muted transition duration-200 group-hover:-translate-y-0.5 group-hover:text-text"
                    />
                    <div>
                      <h4 className="text-base font-medium">{title}</h4>
                      <p className="mt-1 leading-[1.6] text-text-muted">{text}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>

      <Section
        id="access"
        title="People get answers only from what they may open"
        intro="Access is checked while searching, before the AI model sees anything. A document you can't open is never used in your answer."
      >
        <div className="grid gap-10 md:grid-cols-[2fr_3fr]">
          <ul className="space-y-6 leading-[1.6] text-text-muted">
            <li className="flex gap-4">
              <Library size={20} strokeWidth={1.5} aria-hidden className="mt-0.5 shrink-0" />
              <p>
                <strong className="font-medium text-text">Open collections</strong> can be read by
                everyone in the organization.
              </p>
            </li>
            <li className="flex gap-4">
              <Lock size={20} strokeWidth={1.5} aria-hidden className="mt-0.5 shrink-0" />
              <p>
                <strong className="font-medium text-text">Private collections</strong> can be read
                only by people added to them. Even owners must first give themselves access, and that
                is recorded.
              </p>
            </li>
            <li className="flex gap-4">
              <Ban size={20} strokeWidth={1.5} aria-hidden className="mt-0.5 shrink-0" />
              <p>
                <strong className="font-medium text-text">Lost access counts at once.</strong> Old
                answers stay in your chats, but you can no longer open their sources.
              </p>
            </li>
          </ul>
          <div tabIndex={0} role="group" aria-label="What each role can do" className="overflow-x-auto rounded-xl border">
            <table className="w-full text-left max-sm:text-xs">
              <thead>
                <tr className="border-b bg-surface">
                  <th scope="col" className="p-3 font-medium">
                    What each role can do
                  </th>
                  {ROLES.map((role) => (
                    <th key={role} scope="col" className="px-1 py-3 text-center font-medium sm:px-3">
                      {role}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y">
                {PERMISSIONS.map(([action, roles]) => (
                  <tr key={action}>
                    <th scope="row" className="p-3 font-normal">
                      {action}
                    </th>
                    {ROLES.map((role, index) => (
                      <td key={role} className="px-1 py-3 text-center text-text-muted sm:px-3">
                        {index < roles ? (
                          <Check role="img" aria-label="Yes" size={16} className="mx-auto text-text" />
                        ) : (
                          <span aria-label="No" role="img">
                            –
                          </span>
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </Section>

      <Section
        id="limits"
        title="Good to know before you start"
        intro="KnowledgeOS is a free demo that runs on free services, so it has limits."
      >
        <dl className="grid grid-cols-2 gap-x-8 gap-y-8 lg:grid-cols-4">
          {[
            [LIMITS.questionsPerPerson, "questions a day per person"],
            [LIMITS.questionsPerOrganization, "questions a day per organization"],
            [LIMITS.documents, "documents per organization"],
            [`${LIMITS.fileMegabytes} MB`, "per file"],
          ].map(([value, label]) => (
            <div key={label} className="flex flex-col-reverse justify-end">
              <dt className="text-text-muted">{label}</dt>
              <dd className="text-[28px] font-medium">{value}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-10 max-w-2xl rounded-xl border bg-surface p-5 text-base leading-[1.6]">
          Please don&apos;t upload confidential documents. Uploaded files are not checked for viruses
          yet, and their text goes to outside AI services.{" "}
          <Link href="/your-data" className="underline underline-offset-4">
            Where your data goes
          </Link>
        </p>
      </Section>

      <Section id="questions" title="Common questions">
        <div className="max-w-3xl divide-y border-y">
          {QUESTIONS.map(([question, answer]) => (
            <details key={question} className="group">
              <summary className="flex min-h-14 cursor-pointer list-none items-center justify-between gap-4 py-3 text-base font-medium [&::-webkit-details-marker]:hidden">
                {question}
                <ChevronDown
                  size={20}
                  strokeWidth={1.5}
                  aria-hidden
                  className="shrink-0 text-text-muted transition-transform group-open:rotate-180"
                />
              </summary>
              <p className="max-w-2xl pb-5 text-base leading-[1.6] text-text-muted">{answer}</p>
            </details>
          ))}
        </div>
      </Section>

      <section aria-labelledby="start-title" className="flex flex-col items-start gap-6 border-t py-16 md:flex-row md:items-center md:justify-between">
        <div className="space-y-2">
          <h2 id="start-title" className="text-[28px] leading-tight font-medium">
            Try it with one document
          </h2>
          <p className="text-base text-text-muted">
            Create an organization, upload a file and ask your first question.
          </p>
        </div>
        <Link href={start.href} className={cn(buttonVariants(), cta, "group")}>
          {start.label}
          <ArrowRight
            aria-hidden
            size={18}
            strokeWidth={1.5}
            className="transition-transform group-hover:translate-x-1"
          />
        </Link>
      </section>
    </main>
  );
}
