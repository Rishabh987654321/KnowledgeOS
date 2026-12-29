import Link from "next/link";
import type { ReactNode } from "react";

/** A narrow page with one job, such as logging in. */
export function Centered({
  title,
  intro,
  children,
}: {
  title: string;
  intro?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-sm flex-col justify-center gap-6 px-4 py-12">
      <Link href="/" className="text-text-muted hover:text-text">
        KnowledgeOS
      </Link>
      <header className="space-y-2">
        <h1 className="text-xl font-medium">{title}</h1>
        {intro && <p className="text-text-muted">{intro}</p>}
      </header>
      {children}
    </main>
  );
}

export function TextLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="text-text underline underline-offset-4">
      {children}
    </Link>
  );
}
