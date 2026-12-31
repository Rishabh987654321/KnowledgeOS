import type { Metadata } from "next";
import Link from "next/link";
import { CONTACT_EMAIL, LEGAL_UPDATED } from "@/features/site/contact";
import { LIMITS } from "@/features/site/limits";
import { Article, type Topic } from "@/features/site/parts";

export const metadata: Metadata = {
  title: "Terms of use | KnowledgeOS",
  description: "The rules for using the KnowledgeOS demo.",
};

const TOPICS: Topic[] = [
  {
    id: "service",
    title: "What this is",
    content: (
      <p>
        KnowledgeOS is a free demo. It answers questions from documents that you or your organization
        upload. By creating an account you agree to these terms. If you use it for an organization,
        you confirm that you may do so.
      </p>
    ),
  },
  {
    id: "account",
    title: "Your account",
    content: (
      <ul>
        <li>Give an email address that is yours, and keep your password to yourself.</li>
        <li>You are responsible for what happens through your account.</li>
        <li>Tell us if you think someone else is using it.</li>
      </ul>
    ),
  },
  {
    id: "documents",
    title: "Your documents",
    content: (
      <>
        <p>
          Your documents stay yours. You allow KnowledgeOS to store and process them, and to send their
          text to the services listed in the <Link href="/privacy#receivers">privacy notice</Link>,
          only to provide this service to you and your organization.
        </p>
        <p>
          Upload only what you have the right to share this way. Don&apos;t upload confidential
          documents, or sensitive data about other people.
        </p>
      </>
    ),
  },
  {
    id: "rules",
    title: "What isn't allowed",
    content: (
      <ul>
        <li>Anything illegal, or uploading harmful files.</li>
        <li>Trying to reach other people&apos;s data, or to get around access rules or limits.</li>
        <li>Overloading the service, or using it through automated programs.</li>
        <li>Presenting an answer as checked by a person when nobody has checked it.</li>
      </ul>
    ),
  },
  {
    id: "answers",
    title: "Answers can be wrong",
    content: (
      <p>
        Answers are written by an AI model. They can be wrong or incomplete, even with a source beside
        them. They are not legal, medical, financial or safety advice. Read the source before you act
        on an answer.
      </p>
    ),
  },
  {
    id: "availability",
    title: "Limits and availability",
    content: (
      <p>
        Each person can ask {LIMITS.questionsPerPerson} questions a day in an organization. Limits can
        change. The demo can be slow, interrupted, changed or ended at any time, and data can be lost.
        Always keep your own copy of your documents.
      </p>
    ),
  },
  {
    id: "liability",
    title: "Liability",
    content: (
      <p>
        The demo is provided as it is, without a promise that it fits your purpose. As far as the law
        allows, its operator is not liable for damage from using it or from not being able to use it.
        Rights that the law doesn&apos;t let anyone exclude stay untouched.
      </p>
    ),
  },
  {
    id: "ending",
    title: "Ending",
    content: (
      <p>
        You can stop at any time and ask for your account to be deleted. An account that breaks these
        terms can be blocked or deleted.
      </p>
    ),
  },
  {
    id: "changes",
    title: "Changes and questions",
    content: (
      <p>
        If these terms change, the date at the top changes too. Questions go to{" "}
        <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.
      </p>
    ),
  },
];

export default function TermsPage() {
  return (
    <Article
      title="Terms of use"
      intro={`The rules for using this demo, in plain words. Last changed on ${LEGAL_UPDATED}.`}
      topics={TOPICS}
    />
  );
}
