import type { Metadata } from "next";
import Link from "next/link";
import { Article, type Topic } from "@/features/site/parts";
import { Services } from "@/features/site/services";

export const metadata: Metadata = {
  title: "Where your data goes | KnowledgeOS",
  description: "What KnowledgeOS stores, which outside services see it, who can read it and how to delete it.",
};

const TOPICS: Topic[] = [
  {
    id: "stored",
    title: "What is stored",
    content: (
      <ul>
        <li>Your email address, your organizations and your role in each.</li>
        <li>The files you upload, all their versions, and the text read from them.</li>
        <li>Your questions, the answers and their sources.</li>
        <li>Whether you rated an answer as helpful. Admins see how many ratings there are, not which.</li>
        <li>Your name, email address and message, if you use the contact form.</li>
        <li>How many questions and how much text the AI models handled each day.</li>
        <li>
          An activity log of changes to people, access and documents. It names who made a change, not
          what a document says.
        </li>
      </ul>
    ),
  },
  {
    id: "services",
    title: "Which services see it",
    content: (
      <>
        <p>
          The online demo is hosted by other companies, and uses their AI models. That is why you shouldn&apos;t
          upload confidential documents to this demo.
        </p>
        <Services />
        <p>
          Each company has its own rules about what it keeps. The AI models also get the title of a
          document with its passages, which is often its file name. They don&apos;t get your name or
          email address, unless a document or question contains them.
        </p>
      </>
    ),
  },
  {
    id: "people",
    title: "Who can read it",
    content: (
      <ul>
        <li>
          <strong>Other organizations</strong> can&apos;t see your documents, people or chats.
        </li>
        <li>
          <strong>People in your organization</strong> can read open collections, and private ones
          they were added to.
        </li>
        <li>
          <strong>Your chats</strong> are visible only to you, not to owners or admins.
        </li>
        <li>
          <strong>Whoever runs this copy of KnowledgeOS</strong> controls the database and file
          storage, so they are technically able to reach what is stored.
        </li>
      </ul>
    ),
  },
  {
    id: "deleting",
    title: "Deleting",
    content: (
      <>
        <p>
          A deleted document disappears at once. Its file, versions and searchable text are then
          removed in the background.
        </p>
        <ul>
          <li>
            Answers already written stay in people&apos;s chats and may still contain facts from the
            document. Each person can delete their own chats.
          </li>
          <li>A backup made before the deletion keeps the document until that backup is deleted.</li>
          <li>
            You can delete your account on your <Link href="/account">account page</Link>. Your chats
            and email address are removed. Documents you uploaded stay with the organization, unless
            you are the only person in it: then the organization and its documents are deleted too.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: "cookies",
    title: "Cookies and tracking",
    content: (
      <p>
        One cookie keeps you logged in, and scripts on the page can&apos;t read it. Another remembers
        whether you chose the light or dark theme. There are no advertising or analytics trackers. The{" "}
        <Link href="/privacy">privacy notice</Link> has the details.
      </p>
    ),
  },
];

export default function YourDataPage() {
  return (
    <Article
      title="Where your data goes"
      intro="What KnowledgeOS stores, which outside services see it, who can read it and how to delete it."
      topics={TOPICS}
    />
  );
}
