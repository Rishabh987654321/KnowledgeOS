const SERVICES = [
  ["Supabase", "Accounts", "Your email address and password, to log you in and to send you account emails."],
  [
    "Cloudflare",
    "Search",
    "The text of each document, to make it searchable. Then each question and the passages that might answer it.",
  ],
  [
    "Groq",
    "Answers",
    "Your question, the question before it, and the few passages chosen to answer it. If Groq is busy, a model at Cloudflare gets them instead.",
  ],
];

/** Every outside company that receives something. Keep it complete: the privacy notice uses it. */
export function Services() {
  return (
    <dl className="divide-y rounded-xl border">
      {SERVICES.map(([name, job, text]) => (
        <div key={name} className="grid gap-1 p-3 text-sm sm:grid-cols-[8rem_1fr]">
          <dt>
            <span className="block font-medium">{name}</span>
            <span className="text-text-muted">{job}</span>
          </dt>
          <dd>{text}</dd>
        </div>
      ))}
    </dl>
  );
}
