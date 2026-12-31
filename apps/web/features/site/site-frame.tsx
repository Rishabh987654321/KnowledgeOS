import Link from "next/link";
import type { ReactNode } from "react";
import { ThemeMenu } from "@/components/theme-menu";
import { buttonVariants } from "@/components/ui/button";
import { accessToken } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";
import { NAVIGATION } from "./site-links";
import { SiteMenu } from "./site-menu";

const FOOTER = [
  {
    title: "Product",
    links: [
      { href: "/#how-it-works", label: "How it works" },
      { href: "/#features", label: "Features" },
      { href: "/#access", label: "Who can see what" },
      { href: "/#limits", label: "Limits" },
    ],
  },
  {
    title: "Help",
    links: [
      { href: "/guide", label: "Guide" },
      { href: "/#questions", label: "Common questions" },
      { href: "/guide#problems", label: "When a file fails" },
      { href: "/contact", label: "Contact" },
      { href: "/status", label: "System status" },
    ],
  },
  {
    title: "Your data",
    links: [
      { href: "/your-data", label: "Where your data goes" },
      { href: "/your-data#deleting", label: "Deleting" },
      { href: "/privacy", label: "Privacy notice" },
      { href: "/terms", label: "Terms of use" },
    ],
  },
  {
    title: "Account",
    links: [
      { href: "/signup", label: "Sign up" },
      { href: "/login", label: "Log in" },
      { href: "/forgot-password", label: "Reset password" },
    ],
  },
];

const quiet = "rounded-sm text-text-muted underline-offset-4 hover:text-text hover:underline";

/** The top bar and footer around every page that needs no account. */
export async function SiteFrame({ children }: { children: ReactNode }) {
  const signedIn = (await accessToken()) !== null; // only picks a link: the API decides who may enter
  return (
    <div data-site className="flex min-h-dvh flex-col overflow-x-clip">
      <a
        href="#content"
        className="sr-only z-20 rounded-lg bg-text px-4 py-3 text-background focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <header className="sticky top-0 z-10 border-b bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 w-full max-w-6xl items-center gap-6 px-4 md:px-6">
          <Link href="/" className="rounded-sm text-base font-medium">
            KnowledgeOS
          </Link>
          <nav aria-label="Site" className="hidden lg:block">
            <ul className="flex gap-6">
              {NAVIGATION.map(({ href, label }) => (
                <li key={href}>
                  <Link href={href} className={quiet}>
                    {label}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
          <div className="ml-auto flex items-center gap-1 sm:gap-2">
            <ThemeMenu />
            {!signedIn && (
              <Link
                href="/login"
                className={cn(buttonVariants({ variant: "ghost" }), "hidden h-9 px-3 lg:inline-flex")}
              >
                Log in
              </Link>
            )}
            <Link
              href={signedIn ? "/start" : "/signup"}
              className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4 md:h-9")}
            >
              {signedIn ? "Open workspace" : "Sign up"}
            </Link>
            <SiteMenu signedIn={signedIn} />
          </div>
        </div>
      </header>
      <div id="content" tabIndex={-1} className="flex flex-1 flex-col outline-none">
        {children}
      </div>
      <footer className="border-t">
        <div className="mx-auto grid w-full max-w-6xl gap-10 px-4 py-12 md:grid-cols-[1.5fr_repeat(4,1fr)] md:px-6">
          <div className="space-y-2">
            <p className="text-base font-medium">KnowledgeOS</p>
            <p className="max-w-64 text-text-muted">
              Answers from your organization&apos;s documents, with sources you can check.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-8 md:contents">
            {FOOTER.map(({ title, links }) => (
              <nav key={title} aria-label={title} className="space-y-3">
                <p className="font-medium">{title}</p>
                <ul>
                  {links.map(({ href, label }) => (
                    <li key={href}>
                      <Link href={href} className={cn(quiet, "inline-flex min-h-11 items-center md:min-h-8")}>
                        {label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </nav>
            ))}
          </div>
        </div>
        <div className="mx-auto w-full max-w-6xl px-4 md:px-6">
          <p className="border-t py-6 text-xs text-text-muted">
            Answers are written by an AI model and can be wrong. Check the source before you rely on
            one.
          </p>
        </div>
      </footer>
    </div>
  );
}
