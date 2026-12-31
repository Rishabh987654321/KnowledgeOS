import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** One titled part of a public page. The navigation links to its id. */
export function Section({
  id,
  title,
  intro,
  className,
  children,
}: {
  id: string;
  title: string;
  intro?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className={cn("scroll-mt-16 border-t py-16 md:py-20", className)}
    >
      <div className="reveal max-w-2xl space-y-3">
        <h2 id={`${id}-title`} className="text-[28px] leading-tight font-medium text-balance">
          {title}
        </h2>
        {intro && <p className="text-base leading-[1.6] text-text-muted">{intro}</p>}
      </div>
      <div className="reveal mt-10">{children}</div>
    </section>
  );
}

export type Topic = { id: string; title: string; content: ReactNode };

/** A page of explanations with a list of its topics beside it. */
export function Article({ title, intro, topics }: { title: string; intro: string; topics: Topic[] }) {
  return (
    <main className="mx-auto w-full max-w-6xl px-4 py-12 md:px-6 md:py-16">
      <header className="rise max-w-2xl space-y-3">
        <h1 className="text-[28px] leading-tight font-medium">{title}</h1>
        <p className="text-base leading-[1.6] text-text-muted">{intro}</p>
      </header>
      <div className="rise mt-12 grid gap-10 md:grid-cols-[14rem_minmax(0,1fr)]">
        <nav aria-label="On this page" className="self-start md:sticky md:top-24">
          <ul className="border-l">
            {topics.map((topic) => (
              <li key={topic.id}>
                <a
                  href={`#${topic.id}`}
                  className="flex min-h-11 items-center px-4 text-text-muted underline-offset-4 hover:text-text hover:underline md:min-h-9"
                >
                  {topic.title}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="max-w-2xl space-y-14">
          {topics.map((topic) => (
            <section key={topic.id} id={topic.id} aria-labelledby={`${topic.id}-title`} className="scroll-mt-24">
              <h2 id={`${topic.id}-title`} className="text-xl font-medium">
                {topic.title}
              </h2>
              <div className="mt-4 space-y-4 text-base leading-[1.6] [&_ol]:list-decimal [&_ol]:space-y-2 [&_ol]:pl-6 [&_ul]:list-disc [&_ul]:space-y-2 [&_ul]:pl-6 [&_a]:underline [&_a]:underline-offset-4 [&_strong]:font-medium">
                {topic.content}
              </div>
            </section>
          ))}
        </div>
      </div>
    </main>
  );
}
