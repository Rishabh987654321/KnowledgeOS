"use client";

import { Menu } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { NAVIGATION } from "./site-links";

/** The navigation on a phone. */
export function SiteMenu({ signedIn }: { signedIn: boolean }) {
  const [open, setOpen] = useState(false);
  const links = signedIn ? NAVIGATION : [...NAVIGATION, { href: "/login", label: "Log in" }];
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger render={<Button variant="ghost" className="size-11 lg:hidden" aria-label="Open menu" />}>
        <Menu size={20} strokeWidth={1.5} aria-hidden />
      </SheetTrigger>
      <SheetContent side="right" className="w-72 p-3 pt-14">
        <SheetTitle className="sr-only">Menu</SheetTitle>
        <nav aria-label="Site, small screen">
          <ul className="space-y-1">
            {links.map(({ href, label }) => (
              <li key={href}>
                <Link
                  href={href}
                  onClick={() => setOpen(false)}
                  className="flex h-11 items-center rounded-lg px-3 text-base hover:bg-surface-active"
                >
                  {label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </SheetContent>
    </Sheet>
  );
}
