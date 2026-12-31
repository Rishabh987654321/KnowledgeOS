"use client";

import { FileText, MessageSquare, Search, SquarePen } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useDeferredValue, useEffect, useState, useSyncExternalStore, type KeyboardEvent } from "react";
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { useConversations } from "@/features/chat/api";
import { useDocuments } from "@/features/documents/api";
import { cn } from "@/lib/utils";
import { workspacePath } from "@/lib/workspace-address";

export type Place = { path: string; label: string; icon: typeof Search };
type Item = Place & { id: string; group: string };

const EACH = 5;
const never = () => () => {};

/** One box to reach any page, document or chat. Opens with Ctrl+K, or ⌘K on a Mac. */
export function QuickSearch({
  slug,
  places,
  className,
  onNavigate,
  shortcut = false,
}: {
  slug: string;
  places: Place[];
  className: string;
  onNavigate?: () => void;
  /** Only one of these on a page may listen to the keyboard. */
  shortcut?: boolean;
}) {
  const [open, setOpen] = useState(false);
  // Each opening starts empty, also when the last one is still fading out.
  const [opened, setOpened] = useState(0);
  const change = useCallback((next: boolean) => {
    if (next) setOpened((count) => count + 1);
    setOpen(next);
  }, []);
  const key = useSyncExternalStore(
    never,
    () => (/Mac|iPhone|iPad/.test(navigator.userAgent) ? "⌘K" : "Ctrl K"),
    () => "",
  );
  useEffect(() => {
    if (!shortcut) return;
    const listen = (event: globalThis.KeyboardEvent) => {
      if (event.key.toLowerCase() !== "k" || !(event.metaKey || event.ctrlKey) || event.shiftKey || event.altKey) return;
      event.preventDefault();
      change(!open);
    };
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  }, [change, open, shortcut]);
  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger className={className}>
        <Search size={20} strokeWidth={1.5} aria-hidden /> Search
        {shortcut && (
          <kbd aria-hidden className="ml-auto rounded-sm border px-1.5 font-sans text-xs">
            {key}
          </kbd>
        )}
      </DialogTrigger>
      <DialogContent
        showCloseButton={false}
        className="top-[12vh] translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-lg"
      >
        <DialogTitle className="sr-only">Search</DialogTitle>
        <Results
          key={opened}
          slug={slug}
          places={places}
          onDone={() => {
            setOpen(false);
            onNavigate?.();
          }}
        />
      </DialogContent>
    </Dialog>
  );
}

function Results({ slug, places, onDone }: { slug: string; places: Place[]; onDone: () => void }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState(0);
  const q = useDeferredValue(text.trim());
  const documents = useDocuments(slug, { collection_id: "", status: "", q }, q !== "");
  const chats = useConversations(slug, q);

  const items: Item[] = [
    ...[...places, { path: "chat", label: "New chat", icon: SquarePen }]
      .filter((place) => place.label.toLowerCase().includes(q.toLowerCase()))
      .map((place) => ({ ...place, id: `page-${place.label}`, group: "Go to" })),
    ...(q ? (documents.data?.pages[0].items ?? []) : []).slice(0, EACH).map((document) => ({
      ...{ id: document.id, group: "Documents", icon: FileText },
      ...{ label: document.title, path: `documents/${document.id}` },
    })),
    ...(chats.data?.pages[0].items ?? []).slice(0, EACH).map((chat) => ({
      ...{ id: chat.id, group: "Chats", icon: MessageSquare },
      ...{ label: chat.title ?? "", path: `chat/${chat.id}` },
    })),
  ];
  const current = Math.min(chosen, items.length - 1);
  const loading = chats.isPending || (q !== "" && documents.isPending) || q !== text.trim();

  function go(item: Item) {
    router.push(workspacePath(slug, item.path));
    onDone();
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.nativeEvent.isComposing) return;
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step && items.length) {
      event.preventDefault();
      const next = (current + step + items.length) % items.length;
      setChosen(next);
      document.getElementById(`found-${items[next].id}`)?.scrollIntoView({ block: "nearest" });
    }
    if (event.key === "Enter" && items[current]) {
      event.preventDefault();
      go(items[current]);
    }
  }

  return (
    <>
      <div className="flex items-center gap-3 border-b px-4">
        <Search size={20} strokeWidth={1.5} aria-hidden className="shrink-0 text-text-muted" />
        <input
          autoFocus
          role="combobox"
          aria-label="Search pages, documents and chats"
          aria-expanded="true"
          aria-controls="found"
          aria-autocomplete="list"
          aria-activedescendant={items[current] && `found-${items[current].id}`}
          autoComplete="off"
          maxLength={100}
          placeholder="Search pages, documents and chats"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setChosen(0);
          }}
          onKeyDown={onKeyDown}
          className="h-14 min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-text-muted"
        />
      </div>
      <div id="found" role="listbox" aria-label="Results" className="max-h-[50vh] overflow-y-auto p-2 empty:hidden">
        {items.map((item, index) => (
          <div key={item.id} role="presentation">
            {item.group !== items[index - 1]?.group && (
              <p role="presentation" className="px-3 pt-3 pb-1 text-xs text-text-muted">
                {item.group}
              </p>
            )}
            <div
              id={`found-${item.id}`}
              role="option"
              aria-selected={index === current}
              onPointerMove={() => setChosen(index)}
              onClick={() => go(item)}
              className={cn(
                "flex min-h-11 cursor-pointer items-center gap-3 rounded-lg px-3 md:min-h-9",
                index === current && "bg-surface-active",
              )}
            >
              <item.icon size={18} strokeWidth={1.5} aria-hidden className="shrink-0 text-text-muted" />
              <span className="truncate">{item.label}</span>
            </div>
          </div>
        ))}
      </div>
      <p role="status" className={items.length ? "sr-only" : "p-6 text-center text-text-muted"}>
        {items.length ? `${items.length} results` : loading ? "Searching" : "Nothing found"}
      </p>
    </>
  );
}
