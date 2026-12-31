"use client";

import { Toast } from "@base-ui/react/toast";
import { CircleCheck, X } from "lucide-react";
import { toasts } from "@/lib/notify";

function Messages() {
  const { toasts: shown } = Toast.useToastManager();
  return shown.map((toast) => (
    <Toast.Root
      key={toast.id}
      toast={toast}
      className="flex items-center gap-3 rounded-xl border bg-surface py-1 pr-1 pl-4 shadow-lg transition duration-200 data-ending-style:translate-y-2 data-ending-style:opacity-0 data-limited:hidden data-starting-style:translate-y-2 data-starting-style:opacity-0"
    >
      <CircleCheck aria-hidden size={18} strokeWidth={1.5} className="shrink-0 text-success" />
      <Toast.Title className="min-w-0 flex-1 text-sm font-normal break-words" />
      <Toast.Close
        aria-label="Close message"
        className="flex size-11 shrink-0 items-center justify-center rounded-lg text-text-muted outline-none hover:bg-surface-active focus-visible:ring-3 focus-visible:ring-ring/50 md:size-9"
      >
        <X aria-hidden size={16} strokeWidth={1.5} />
      </Toast.Close>
    </Toast.Root>
  ));
}

export function Toaster() {
  return (
    <Toast.Provider toastManager={toasts} limit={3}>
      <Toast.Portal>
        <Toast.Viewport className="fixed inset-x-4 top-4 z-60 mx-auto flex max-w-80 flex-col gap-2 outline-none">
          <Messages />
        </Toast.Viewport>
      </Toast.Portal>
    </Toast.Provider>
  );
}
