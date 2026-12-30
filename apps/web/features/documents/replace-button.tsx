"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { controlSize } from "@/components/form";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/client";
import { ACCEPTED, FileUpload } from "./upload";

/** Uploads a new version. The active one stays in use until this one is ready. */
export function ReplaceButton({
  slug,
  documentId,
  onError,
}: {
  slug: string;
  documentId: string;
  onError: (message: string | null) => void;
}) {
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [percent, setPercent] = useState<number | null>(null);

  async function send(file: File) {
    onError(null);
    setPercent(0);
    try {
      await new FileUpload(slug, { documentId }, file).run(setPercent);
    } catch (error) {
      onError(messageOf(error));
    }
    setPercent(null);
    void client.invalidateQueries({ queryKey: ["org", slug] });
  }

  return (
    <>
      <Button
        variant="outline"
        className={controlSize}
        disabled={percent !== null}
        onClick={() => input.current?.click()}
      >
        {percent === null ? "Replace" : percent < 100 ? `Uploading ${percent}%` : "Checking"}
      </Button>
      <input
        ref={input}
        type="file"
        hidden
        aria-label="New version"
        accept={ACCEPTED}
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = ""; // so the same file can be chosen again
          if (file) void send(file);
        }}
      />
    </>
  );
}
