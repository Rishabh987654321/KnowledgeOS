import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center gap-8 px-4 py-12">
      <header className="space-y-3">
        <h1 className="text-[28px] font-medium">KnowledgeOS</h1>
        <p className="text-base text-text-muted">
          Ask questions about your organization&apos;s documents and check every answer.
        </p>
      </header>
      <div className="flex gap-3">
        <Link href="/signup" className={cn(buttonVariants(), "h-11 px-4 md:h-9")}>
          Sign up
        </Link>
        <Link
          href="/login"
          className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4 md:h-9")}
        >
          Log in
        </Link>
      </div>
    </main>
  );
}
