import { HealthStatus } from "@/features/health/health-status";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center gap-8 px-4 py-12">
      <header className="space-y-2">
        <h1 className="text-[28px] font-medium">KnowledgeOS</h1>
        <p className="text-base text-text-muted">
          Ask questions about your organization&apos;s documents and check every answer.
        </p>
      </header>
      <HealthStatus />
    </main>
  );
}
