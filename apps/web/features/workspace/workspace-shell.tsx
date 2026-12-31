"use client";

import { ChartNoAxesColumn, Check, CircleQuestionMark, CircleUserRound, ChevronsUpDown, FileText, LayoutDashboard, Library, LogOut, Menu, MessageSquare, Plus, Settings, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Providers } from "@/app/providers";
import { ThemeMenu } from "@/components/theme-menu";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { logOut } from "@/features/auth/actions";
import type { Schemas, Workspace } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import { useWorkspace, WorkspaceContext } from "./context";
import { QuickSearch } from "./quick-search";
import { workspacePath } from "@/lib/workspace-address";

const NAVIGATION = [
  { path: "", label: "Dashboard", icon: LayoutDashboard, adminOnly: false },
  { path: "chat", label: "AI Chat", icon: MessageSquare, adminOnly: false },
  { path: "knowledge", label: "Knowledge Base", icon: Library, adminOnly: false },
  { path: "documents", label: "Documents", icon: FileText, adminOnly: false },
  { path: "team", label: "Team", icon: Users, adminOnly: false },
  { path: "usage", label: "Usage", icon: ChartNoAxesColumn, adminOnly: true },
  { path: "settings", label: "Settings", icon: Settings, adminOnly: true },
];

const icon = { size: 20, strokeWidth: 1.5, "aria-hidden": true } as const;
const row = "flex h-11 w-full items-center gap-3 rounded-lg px-3 text-left md:h-9";

function OrganizationSwitcher() {
  const { workspace, me } = useWorkspace();
  const router = useRouter();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={`Organization: ${workspace.name}. Switch organization`}
        className={cn(row, "border bg-surface outline-none focus-visible:ring-3 focus-visible:ring-ring/50")}
      >
        <span className="truncate font-medium">{workspace.name}</span>
        <ChevronsUpDown {...icon} size={16} className="ml-auto shrink-0 text-text-muted" />
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-60">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Your organizations</DropdownMenuLabel>
          {me.memberships.map((org) => (
            <DropdownMenuItem key={org.slug} onClick={() => router.push(workspacePath(org.slug))}>
              <span className="truncate">{org.name}</span>
              {org.slug === workspace.slug && (
                <Check aria-label="Current" size={16} className="ml-auto" />
              )}
            </DropdownMenuItem>
          ))}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => router.push("/onboarding")}>
          <Plus {...icon} size={16} /> New organization
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function Sidebar({ onNavigate, shortcut }: { onNavigate?: () => void; shortcut?: boolean }) {
  const { workspace, me, isAdmin } = useWorkspace();
  const pathname = usePathname();
  const pages = NAVIGATION.filter((item) => isAdmin || !item.adminOnly);
  return (
    <div className="flex h-full flex-col gap-4 p-3">
      <OrganizationSwitcher />
      <QuickSearch
        slug={workspace.slug}
        places={pages}
        shortcut={shortcut}
        onNavigate={onNavigate}
        className={cn(
          row,
          "-my-1 text-text-muted outline-none transition-colors hover:bg-surface-active focus-visible:ring-3 focus-visible:ring-ring/50",
        )}
      />
      <nav aria-label="Main">
        <ul className="space-y-1">
          {pages.map((item) => {
            const href = workspacePath(workspace.slug, item.path);
            const active = item.path ? pathname.startsWith(href) : pathname === href;
            return (
              <li key={item.path}>
                <Link
                  href={href}
                  onClick={onNavigate}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    row,
                    "transition-colors hover:bg-surface-active",
                    active ? "bg-surface-active text-text" : "text-text-muted",
                  )}
                >
                  <item.icon {...icon} /> {item.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      <div className="mt-auto space-y-1 border-t pt-3">
        <p className="truncate px-3 text-xs text-text-muted" title={me.email}>
          {me.email}
        </p>
        <Link
          href="/account"
          onClick={onNavigate}
          className={cn(row, "text-text-muted transition-colors hover:bg-surface-active")}
        >
          <CircleUserRound {...icon} /> Account
        </Link>
        <Link
          href="/guide"
          onClick={onNavigate}
          className={cn(row, "text-text-muted transition-colors hover:bg-surface-active")}
        >
          <CircleQuestionMark {...icon} /> Guide
        </Link>
        <ThemeMenu wide />
        <form action={logOut}>
          <button className={cn(row, "text-text-muted transition-colors hover:bg-surface-active")}>
            <LogOut {...icon} /> Log out
          </button>
        </form>
      </div>
    </div>
  );
}

export function WorkspaceShell({
  workspace,
  me,
  children,
}: {
  workspace: Workspace;
  me: Schemas["MeOut"];
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  // Chat fills the window and scrolls inside, so that the question box stays in view.
  const fullHeight = usePathname().startsWith(workspacePath(workspace.slug, "chat"));
  const isAdmin = workspace.role === "owner" || workspace.role === "admin";
  return (
    <WorkspaceContext value={{ workspace, me, isAdmin }}>
      <Providers>
      <div className={cn("flex flex-col md:pl-64", fullHeight ? "h-dvh" : "min-h-dvh")}>
        <aside className="fixed inset-y-0 left-0 hidden w-64 border-r md:block">
          <Sidebar shortcut />
        </aside>
        <header className="flex items-center gap-2 border-b p-2 md:hidden">
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger
              render={<Button variant="ghost" className="size-11" aria-label="Open menu" />}
            >
              <Menu {...icon} />
            </SheetTrigger>
            <SheetContent side="left" className="w-72 p-0 pt-10">
              <SheetTitle className="sr-only">Menu</SheetTitle>
              <Sidebar onNavigate={() => setOpen(false)} />
            </SheetContent>
          </Sheet>
          <span className="truncate font-medium">{workspace.name}</span>
        </header>
        <main
          className={
            fullHeight ? "min-h-0 flex-1" : "page mx-auto w-full max-w-4xl space-y-8 px-4 py-8"
          }
        >
          {children}
        </main>
      </div>
      </Providers>
    </WorkspaceContext>
  );
}
