import type { Metadata } from "next";
import Link from "next/link";
import { CONTACT_EMAIL, LEGAL_UPDATED } from "@/features/site/contact";
import { Article, type Topic } from "@/features/site/parts";
import { Services } from "@/features/site/services";

export const metadata: Metadata = {
  title: "Privacy notice | KnowledgeOS",
  description: "Which personal data KnowledgeOS collects, why, who receives it and what you can ask for.",
};

const email = <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>;

const TOPICS: Topic[] = [
  {
    id: "who",
    title: "Who is responsible",
    content: (
      <>
        <p>
          KnowledgeOS is a free demo. For anything about your data, write to whoever runs it at {email} or use the <Link href="/contact">contact form</Link>.
        </p>
        <p>
          If an organization invited you, it decides which documents are uploaded and who may read
          them. Ask it first about those documents.
        </p>
      </>
    ),
  },
  {
    id: "collected",
    title: "What is collected, and why",
    content: (
      <ul>
        <li>
          <strong>Account:</strong> your email address, a protected form of your password, and your
          organizations and roles. Needed to log you in and decide what you may open.
        </li>
        <li>
          <strong>Documents:</strong> the files you upload and the text read from them. Needed to
          answer questions.
        </li>
        <li>
          <strong>Chats:</strong> your questions, the answers and their sources. Kept so that you can
          read them again. If you rate an answer, the rating is kept with it.
        </li>
        <li>
          <strong>Activity:</strong> who changed people, access or documents, and how much each person
          uses the service. Needed for security and for the limits.
        </li>
        <li>
          <strong>Contact form:</strong> your name, email address and message. Needed to answer you.
        </li>
        <li>
          <strong>Technical records:</strong> the time, address and result of each request to the
          service, without its content. Needed to find faults. Companies that carry the traffic may
          also record your IP address.
        </li>
      </ul>
    ),
  },
  {
    id: "receivers",
    title: "Who receives it",
    content: (
      <>
        <p>
          Your data isn&apos;t sold and isn&apos;t used for advertising. These companies receive what
          they need to do their part, possibly in another country than yours:
        </p>
        <Services />
        <p>
          Documents can be read by people in your organization who have access to them. Your chats are
          shown only to you.
        </p>
      </>
    ),
  },
  {
    id: "keeping",
    title: "How long it is kept",
    content: (
      <ul>
        <li>Documents and chats: until you or your organization delete them.</li>
        <li>
          Facts from a deleted document can remain in answers already written, and in backups until
          those are deleted.
        </li>
        <li>
          Your account: until you delete it on your <Link href="/account">account page</Link>. That
          removes your email address, password and chats. Documents and activity records stay with your
          organization, without your name. If you are the only person in an organization, it is deleted
          with its documents.
        </li>
        <li>Contact messages: until your question is settled, or until you ask for their deletion.</li>
      </ul>
    ),
  },
  {
    id: "rights",
    title: "What you can ask for",
    content: (
      <>
        <p>
          You can ask for a copy of the data about you, for a correction, or for its deletion. Write to{" "}
          {email} from the email address of your account. Deleting your
          account is also possible on your <Link href="/account">account page</Link>.
        </p>
        <p>
          Depending on where you live, the law may give you more rights, such as objecting to a use or
          complaining to a data protection authority.
        </p>
      </>
    ),
  },
  {
    id: "cookies",
    title: "Cookies",
    content: (
      <p>
        One cookie keeps you logged in, and one remembers whether you chose the light or dark theme.
        While you sign up or reset your password, a further one protects that step. There are no
        advertising or analytics cookies.
      </p>
    ),
  },
  {
    id: "security",
    title: "How it is protected",
    content: (
      <p>
        Every request is checked for who is asking and what they may open, and the database keeps
        organizations apart as a second barrier. No system is perfectly safe, and uploaded files are
        not checked for viruses yet. Please don&apos;t upload confidential documents or other
        people&apos;s sensitive data.
      </p>
    ),
  },
  {
    id: "changes",
    title: "Changes",
    content: <p>If this notice changes, the date at the top changes too.</p>,
  },
];

export default function PrivacyPage() {
  return (
    <Article
      title="Privacy notice"
      intro={`Which personal data KnowledgeOS collects, why, and what you can ask for. Last changed on ${LEGAL_UPDATED}.`}
      topics={TOPICS}
    />
  );
}
