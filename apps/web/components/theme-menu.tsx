"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { buttonVariants } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { THEME_COOKIE, THEMES, themeFrom, type Theme } from "@/lib/theme";
import { cn } from "@/lib/utils";

const LOOKS: Record<Theme, { label: string; icon: typeof Sun }> = {
  dark: { label: "Dark", icon: Moon },
  light: { label: "Light", icon: Sun },
  system: { label: "Same as my device", icon: Monitor },
};
const YEAR = 365 * 24 * 60 * 60;

const listeners = new Set<() => void>();
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};
/** The class on <html> is the one place that holds the choice. The server sets it from the cookie. */
const current = () => THEMES.find((theme) => document.documentElement.classList.contains(theme)) ?? "dark";

function apply(theme: Theme) {
  document.documentElement.classList.remove(...THEMES);
  document.documentElement.classList.add(theme);
  const secure = location.protocol === "https:" ? "; secure" : "";
  document.cookie = `${THEME_COOKIE}=${theme}; path=/; max-age=${YEAR}; samesite=lax${secure}`;
  flushSync(() => listeners.forEach((listener) => listener()));
}

export function ThemeMenu({ wide = false }: { wide?: boolean }) {
  const theme = useSyncExternalStore(subscribe, current, () => "dark" as const);
  const { label, icon: Icon } = LOOKS[theme];

  function choose(value: string) {
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (still || !document.startViewTransition) apply(themeFrom(value));
    else document.startViewTransition(() => apply(themeFrom(value)));
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={`Theme: ${label}`}
        className={cn(
          buttonVariants({ variant: "ghost" }),
          wide
            ? "h-11 w-full justify-start gap-3 px-3 font-normal text-text-muted md:h-9"
            : "size-11 md:size-9",
        )}
      >
        <Icon className="size-5" strokeWidth={1.5} aria-hidden />
        {wide && "Theme"}
      </DropdownMenuTrigger>
      <DropdownMenuContent align={wide ? "start" : "end"} className="w-52">
        <DropdownMenuRadioGroup value={theme} onValueChange={choose}>
          {THEMES.map((value) => {
            const { label: name, icon: Look } = LOOKS[value];
            return (
              <DropdownMenuRadioItem key={value} value={value} closeOnClick className="min-h-11 gap-3 md:min-h-8">
                <Look strokeWidth={1.5} aria-hidden /> {name}
              </DropdownMenuRadioItem>
            );
          })}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
