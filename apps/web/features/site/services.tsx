const SERVICES = [
  [
    "Render",
    "Website",
    "Runs the website and the program behind it, in Singapore. Everything you send or read passes through it.",
  ],
  [
    "Neon",
    "Database",
    "Keeps the text read from documents, chats, organizations and email addresses, in Singapore.",
  ],
  ["Supabase", "Accounts", "Your email address and password, to log you in and to send you account emails."],
  [
    "Cloudflare",
    "Files and search",
    "Keeps the uploaded files. Its AI models get the text of each document, to make it searchable, then each question and the passages that might answer it.",
  ],
  [
    "Groq",
    "Answers",
    "Your question, the question before it, and the few passages chosen to answer it. If Groq is busy, a model at Cloudflare gets them instead.",
  ],
];

/** Describes the hosted demo. Every outside company that receives something. Keep it complete: the privacy notice uses it. */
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
