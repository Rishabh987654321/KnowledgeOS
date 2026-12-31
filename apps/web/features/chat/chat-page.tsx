"use client";

import { History, SquarePen } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useDeferredValue, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ConfirmButton } from "@/components/confirm-button";
import { controlSize, Field, FormError, SubmitButton } from "@/components/form";
import { ListStates, LoadError } from "@/components/list";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useWorkspace } from "@/features/workspace/context";
import { ApiError, messageOf } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import { AnswerText, SourceCards } from "./answer";
import { AnswerActions } from "./answer-actions";
import { useConversation, useConversations, useMessages, useQuestionsLeft, useRemove, useRename, type Message } from "./api";
import { Composer } from "./composer";
import { SourcePanel, type OpenSource } from "./source-panel";
import { Suggestions } from "./suggestions";
import { useAsk, type Live } from "./use-ask";
import { failedAnswerText, problemText } from "./wording";
import { workspacePath } from "@/lib/workspace-address";

type Fresh = { count: number; id: string | null; opened: boolean };

export function ChatPage() {
  const { slug } = useWorkspace().workspace;
  const router = useRouter();
  const pathname = usePathname();
  const id = pathname.split("/")[4] || null;
  // A new chat gets its address while its first answer is being written. Keeping its key then
  // means that answer isn't thrown away. Once that address has been open, an address without an ID
  // is another new chat.
  const [fresh, setFresh] = useState<Fresh>({ count: 0, id: null, opened: false });
  if (id !== null && id === fresh.id && !fresh.opened) setFresh({ ...fresh, opened: true });
  const count = fresh.count + (fresh.opened && id === null ? 1 : 0);
  const key = id === null || id === fresh.id ? `new-${count}` : id;

  const startNew = () => {
    setFresh((last) => ({ count: last.count + 2, id: null, opened: false }));
    router.push(workspacePath(slug, "chat"));
  };
  const onCreated = useCallback(
    (created: string) => {
      setFresh((last) => ({
        count: last.count + (last.opened ? 1 : 0),
        id: created,
        opened: false,
      }));
      window.history.replaceState(null, "", workspacePath(slug, `chat/${created}`));
    },
    [slug],
  );
  return (
    <div className="flex h-full min-h-0">
      <aside className="relative hidden w-60 shrink-0 overflow-y-auto border-r p-3 lg:block">
        <ChatHistory slug={slug} current={id} onNew={startNew} />
      </aside>
      <ConversationView key={key} slug={slug} id={id} onNew={startNew} onCreated={onCreated} />
    </div>
  );
}

function ChatHistory({
  slug,
  current,
  onNew,
  onNavigate,
}: {
  slug: string;
  current: string | null;
  onNew: () => void;
  onNavigate?: () => void;
}) {
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim());
  const conversations = useConversations(slug, q);
  const items = conversations.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <nav aria-label="Chats" className="space-y-3">
      <Button
        variant="outline"
        className={cn(controlSize, "w-full justify-start")}
        onClick={() => {
          onNew();
          onNavigate?.();
        }}
      >
        <SquarePen aria-hidden /> New chat
      </Button>
      {(q || items.length > 0) && (
        <input
          type="search"
          aria-label="Search your chats"
          placeholder="Search your chats"
          maxLength={100}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          className={cn(
            controlSize,
            "w-full rounded-lg border border-border-control bg-transparent px-3 outline-none placeholder:text-text-muted focus-visible:ring-3 focus-visible:ring-ring/50",
          )}
        />
      )}
      <ListStates label="chats" query={conversations}>
        {items.length === 0 ? (
          <p className="px-3 text-text-muted">
            {q ? "No chat has these words." : "Your chats appear here. Only you can see them."}
          </p>
        ) : (
          <ul className="space-y-1">
            {items.map((item) => (
              <li key={item.id}>
                <Link
                  href={workspacePath(slug, `chat/${item.id}`)}
                  onClick={onNavigate}
                  aria-current={item.id === current ? "page" : undefined}
                  title={item.title ?? undefined}
                  className={cn(
                    "flex h-11 items-center rounded-lg px-3 hover:bg-surface-active md:h-9",
                    item.id === current ? "bg-surface-active text-text" : "text-text-muted",
                  )}
                >
                  <span className="truncate">{item.title}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </ListStates>
    </nav>
  );
}

function ConversationView({
  slug,
  id,
  onNew,
  onCreated,
}: {
  slug: string;
  id: string | null;
  onNew: () => void;
  onCreated: (id: string) => void;
}) {
  const [text, setText] = useState("");
  const [collectionId, setCollectionId] = useState("");
  const [source, setSource] = useState<OpenSource | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const conversation = useConversation(slug, id);
  const query = useMessages(slug, id);
  // Given back only if nothing new was typed meanwhile, so neither text is lost.
  const onRefused = useCallback((refused: string) => setText((now) => now || refused), []);
  const { live, problem, announcement, ask, stop } = useAsk(slug, id, { onCreated, onRefused });

  const saved = (query.data?.pages.flatMap((page) => page.items) ?? []).toReversed();
  const liveQuestion = live && saved.find((message) => message.client_message_id === live.clientId);
  const shown = saved.filter(
    (message) => !live || (message.id !== liveQuestion?.id && message.reply_to !== liveQuestion?.id),
  );
  const elsewhere = !live && saved.some((message) => message.status === "streaming");
  const last = shown.at(-1);
  const { scroller, onScroll, follow } = useStickToEnd(`${live?.text.length}/${live?.stage}/${saved.length}`);

  const missing =
    id && conversation.error instanceof ApiError && [404, 422].includes(conversation.error.status);
  const send = () => {
    follow();
    setText("");
    void ask(text.trim(), collectionId);
  };
  const retry = (answer: Message) => {
    const question = saved.find((message) => message.id === answer.reply_to);
    if (!question?.client_message_id) return;
    follow();
    void ask(question.content, collectionId, question.client_message_id);
  };

  let body: ReactNode;
  if (missing) {
    body = (
      <div className="space-y-2">
        <h1 className="text-xl font-medium">Chat not found</h1>
        <p className="text-text-muted">It was deleted, or it belongs to someone else.</p>
      </div>
    );
  } else if (query.isError && !live) {
    body = <LoadError error={query.error} retry={query.refetch} />;
  } else if (id && query.isPending && !live) {
    body = (
      <div role="status" aria-label="Loading chat" className="space-y-4">
        <Skeleton className="h-6 w-2/3" />
        <Skeleton className="h-24" />
      </div>
    );
  } else if (shown.length === 0 && !live) {
    body = (
      <div className="space-y-2 pt-[12vh] text-center">
        <h1 className="text-xl font-medium">Ask about your documents</h1>
        <p className="text-text-muted">
          Answers use only documents you can see, and link to the passages they came from.
        </p>
        <Suggestions
          slug={slug}
          collectionId={collectionId}
          onChoose={(question) => {
            setText(question);
            document.getElementById("question")?.focus();
          }}
        />
      </div>
    );
  } else {
    body = (
      <>
        {query.hasNextPage && (
          <Button
            variant="outline"
            className={controlSize}
            disabled={query.isFetchingNextPage}
            onClick={() => query.fetchNextPage()}
          >
            Show earlier messages
          </Button>
        )}
        {shown.map((message) =>
          message.role === "user" ? (
            <QuestionText key={message.id}>{message.content}</QuestionText>
          ) : (
            <SavedAnswer
              key={message.id}
              slug={slug}
              chatId={id}
              message={message}
              onOpen={(sourceId) => setSource({ messageId: message.id, sourceId })}
              onRetry={message === last && !live ? () => retry(message) : undefined}
            />
          ),
        )}
        {live && (
          <LiveAnswer
            slug={slug}
            live={live}
            onOpen={(sourceId) =>
              live.finished && setSource({ messageId: live.finished.id, sourceId })
            }
          />
        )}
      </>
    );
  }

  return (
    <section aria-label="Chat" className="flex min-w-0 flex-1 flex-col">
      <header className="flex h-14 shrink-0 items-center gap-2 border-b px-4">
        <Sheet open={historyOpen} onOpenChange={setHistoryOpen}>
          <SheetTrigger
            render={<Button variant="ghost" className="size-11 lg:hidden" aria-label="Show chats" />}
          >
            <History aria-hidden />
          </SheetTrigger>
          <SheetContent side="left" className="w-72 overflow-y-auto p-3 pt-12">
            <SheetTitle className="sr-only">Chats</SheetTitle>
            <ChatHistory slug={slug} current={id} onNew={onNew} onNavigate={() => setHistoryOpen(false)} />
          </SheetContent>
        </Sheet>
        <p className="min-w-0 flex-1 truncate font-medium">{conversation.data?.title ?? "New chat"}</p>
        {id && conversation.data?.title && (
          <>
            <RenameDialog slug={slug} id={id} title={conversation.data.title} />
            <DeleteChat slug={slug} id={id} onDeleted={onNew} />
          </>
        )}
      </header>
      {/* Relative, or text hidden with sr-only inside it would make the whole page scroll. */}
      <div ref={scroller} onScroll={onScroll} className="relative min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-[720px] space-y-6 px-4 py-6">{body}</div>
      </div>
      <div className="mx-auto w-full max-w-[720px] shrink-0 space-y-2 px-4 pb-4">
        <FormError>{problem ? problemText(problem) : null}</FormError>
        {elsewhere && (
          <p className="text-text-muted">An answer is still being written in this chat.</p>
        )}
        {!missing && (
          <Composer
            slug={slug}
            text={text}
            onText={setText}
            collectionId={collectionId}
            onCollection={setCollectionId}
            busy={live !== null}
            onSend={send}
            onStop={stop}
          />
        )}
        <p className="text-center text-xs text-text-muted">
          Answers can be wrong. Open the sources to check them. <QuestionsLeft slug={slug} />
        </p>
      </div>
      <p role="status" className="sr-only">
        {announcement}
      </p>
      <SourcePanel slug={slug} conversationId={id} source={source} onClose={() => setSource(null)} />
    </section>
  );
}

function QuestionsLeft({ slug }: { slug: string }) {
  const { data } = useQuestionsLeft(slug);
  if (!data) return null;
  if (data.left === 0) {
    const time = new Date(data.resets_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    return <span className="text-danger">No questions left today. More are available at {time}.</span>;
  }
  return (
    <span className={data.left <= 3 ? "text-text" : undefined}>
      {data.left === 1 ? "1 question" : `${data.left} questions`} left today.
    </span>
  );
}

/** Stays at the end while text arrives, unless the reader has scrolled up. */
function useStickToEnd(content: string) {
  const scroller = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  useLayoutEffect(() => {
    const element = scroller.current;
    if (element && atEnd.current) element.scrollTop = element.scrollHeight;
  }, [content]);
  return {
    scroller,
    onScroll: () => {
      const element = scroller.current;
      if (!element) return;
      atEnd.current = element.scrollHeight - element.scrollTop - element.clientHeight < 40;
    },
    follow: () => {
      atEnd.current = true;
    },
  };
}

function QuestionText({ children }: { children: string }) {
  return (
    <div className="rise border-t pt-6 first:border-0 first:pt-0">
      <p className="text-xs text-text-muted">You</p>
      <h2 className="text-base font-medium break-words whitespace-pre-wrap">{children}</h2>
    </div>
  );
}

function Notice({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border bg-surface px-3 py-2 text-text-muted">{children}</p>;
}

function AnswerNotices({
  slug,
  status,
  cutShort,
}: {
  slug: string;
  status?: Message["citation_status"];
  cutShort: boolean;
}) {
  return (
    <>
      {status === "unverified" && (
        <Notice>
          Some of this answer isn&apos;t linked to a source. Check it before relying on it.
        </Notice>
      )}
      {status === "insufficient_evidence" && (
        <Notice>
          Try searching in another collection, or{" "}
          <Link href={workspacePath(slug, "documents")} className="text-text underline underline-offset-4">
            add a document
          </Link>{" "}
          that covers it.
        </Notice>
      )}
      {cutShort && <Notice>This answer reached its length limit. Ask for the rest if you need it.</Notice>}
    </>
  );
}

function SavedAnswer({
  slug,
  chatId,
  message,
  onOpen,
  onRetry,
}: {
  slug: string;
  chatId: string | null;
  message: Message;
  onOpen: (sourceId: string) => void;
  onRetry?: () => void;
}) {
  const { content, citations, status } = message;
  const stopped = status === "failed" || status === "cancelled";
  return (
    <div className="space-y-4">
      {content && <AnswerText text={content} citations={citations} onOpen={onOpen} />}
      {citations.length > 0 && <SourceCards text={content} citations={citations} onOpen={onOpen} />}
      <AnswerNotices
        slug={slug}
        status={message.citation_status}
        cutShort={message.error_code === "answer_cut_short"}
      />
      {status === "complete" && chatId && <AnswerActions slug={slug} chatId={chatId} message={message} />}
      {stopped && (
        <div className="flex flex-wrap items-center gap-3 text-text-muted">
          <p>
            {status === "cancelled"
              ? "This answer was stopped before it was finished."
              : failedAnswerText(message.error_code, content !== "")}
          </p>
          {onRetry && (
            <Button variant="outline" className={controlSize} onClick={onRetry}>
              Try again
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

const STAGES: Record<Live["stage"], string> = {
  sending: "Sending",
  retrieving: "Searching documents",
  reranking: "Choosing the best passages",
  generating: "Writing answer",
};

function LiveAnswer({
  slug,
  live,
  onOpen,
}: {
  slug: string;
  live: Live;
  onOpen: (sourceId: string) => void;
}) {
  const { text, finished } = live;
  return (
    <>
      <QuestionText>{live.question}</QuestionText>
      <div className="space-y-4">
        {text ? (
          <AnswerText text={text} citations={finished?.citations} onOpen={onOpen} />
        ) : (
          <p className="shimmer w-fit">{STAGES[live.stage]}</p>
        )}
        {finished && finished.citations.length > 0 && (
          <SourceCards text={text} citations={finished.citations} onOpen={onOpen} />
        )}
        {finished && (
          <AnswerNotices slug={slug} status={finished.status} cutShort={finished.cutShort} />
        )}
      </div>
    </>
  );
}

function RenameDialog({ slug, id, title }: { slug: string; id: string; title: string }) {
  const [open, setOpen] = useState(false);
  const rename = useRename(slug, id);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="ghost" className={controlSize} />}>Rename</DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Rename chat</DialogTitle>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            const name = String(new FormData(event.currentTarget).get("title"));
            rename.mutate(name, { onSuccess: () => setOpen(false) });
          }}
        >
          <Field id="title" label="Name" required maxLength={120} autoComplete="off" defaultValue={title} />
          <FormError>{rename.error && messageOf(rename.error)}</FormError>
          <SubmitButton pending={rename.isPending}>Save name</SubmitButton>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function DeleteChat({ slug, id, onDeleted }: { slug: string; id: string; onDeleted: () => void }) {
  const remove = useRemove(slug, id);
  return (
    <>
      <FormError>{remove.error && messageOf(remove.error)}</FormError>
      <ConfirmButton
        label="Delete chat"
        title="Delete this chat?"
        danger
        onConfirm={() => remove.mutate(undefined, { onSuccess: onDeleted })}
      >
        Its questions and answers are removed for good. Your documents stay.
      </ConfirmButton>
    </>
  );
}
