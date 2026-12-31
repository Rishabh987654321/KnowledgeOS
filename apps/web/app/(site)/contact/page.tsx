import { Mail } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { CONTACT_EMAIL } from "@/features/site/contact";
import { ContactForm } from "@/features/site/contact-form";

export const metadata: Metadata = {
  title: "Contact | KnowledgeOS",
  description: "Ask a question about KnowledgeOS, report a problem or ask about your data.",
};

export default function ContactPage() {
  return (
    <main className="mx-auto grid w-full max-w-6xl gap-10 px-4 py-12 md:grid-cols-[2fr_3fr] md:px-6 md:py-16">
      <div className="rise space-y-8">
        <header className="space-y-3">
          <h1 className="text-[28px] leading-tight font-medium">Contact</h1>
          <p className="text-base leading-[1.6] text-text-muted">
            Ask a question, report a problem, or ask what is stored about you.
          </p>
        </header>
        <div className="flex gap-4">
          <Mail size={20} strokeWidth={1.5} aria-hidden className="mt-0.5 shrink-0 text-text-muted" />
          <div className="min-w-0">
            <h2 className="text-base font-medium">Rather write an email?</h2>
            <a href={`mailto:${CONTACT_EMAIL}`} className="break-all underline underline-offset-4">
              {CONTACT_EMAIL}
            </a>
          </div>
        </div>
        <p className="leading-[1.6] text-text-muted">
          The <Link href="/guide" className="text-text underline underline-offset-4">guide</Link>{" "}
          explains how everything works and what to do when a file fails. What you write here is stored
          so that you can get an answer. See the{" "}
          <Link href="/privacy" className="text-text underline underline-offset-4">
            privacy notice
          </Link>
          .
        </p>
      </div>
      <div className="rise">
        <ContactForm />
      </div>
    </main>
  );
}
