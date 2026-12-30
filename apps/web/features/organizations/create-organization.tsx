"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Field, FormError, SubmitButton } from "@/components/form";
import { api, ApiError, messageOf, type Schemas, type Workspace } from "@/lib/api/client";
import { slugFrom, SLUG_PATTERN } from "./slug";
import { workspacePath } from "@/lib/workspace-address";

function useSettled(value: string, delay = 300): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

export function CreateOrganization({ baseUrl }: { baseUrl: string }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [customSlug, setCustomSlug] = useState<string | null>(null);
  const slug = customSlug ?? slugFrom(name);
  const settled = useSettled(slug);
  const valid = SLUG_PATTERN.test(slug);

  const availability = useQuery({
    queryKey: ["slug", settled],
    queryFn: () => api<Schemas["SlugAvailability"]>(`/slugs/${settled}/availability`),
    enabled: SLUG_PATTERN.test(settled),
    retry: false,
  });
  const create = useMutation({
    mutationFn: () => api<Workspace>("/orgs", "POST", { name, slug }),
    onSuccess: (org) => router.push(workspacePath(org.slug)),
  });

  const status = slug === settled ? availability.data?.status : undefined;
  let slugError: string | undefined;
  if (slug && !valid) {
    slugError = "Use 3 to 40 lowercase letters, numbers or dashes, starting and ending with a letter or number.";
  } else if (status === "taken" || (create.error as ApiError | null)?.code === "slug_taken") {
    slugError = "That address is already in use.";
  } else if (status === "reserved") {
    slugError = "That address is reserved. Choose another.";
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate();
      }}
    >
      <Field
        id="name"
        label="Organization name"
        value={name}
        maxLength={80}
        autoComplete="organization"
        required
        onChange={(event) => {
          setName(event.target.value);
          create.reset();
        }}
      />
      <Field
        id="slug"
        label="Web address"
        value={slug}
        required
        spellCheck={false}
        autoCapitalize="none"
        error={slugError}
        hint={
          <span aria-live="polite">
            <span className="font-mono break-all">
              {baseUrl}/org/{slug || "your-team"}
            </span>
            {status === "free" && <span className="text-success"> is available</span>}
          </span>
        }
        onChange={(event) => {
          setCustomSlug(event.target.value.toLowerCase());
          create.reset();
        }}
      />
      <FormError>{create.error && !slugError ? messageOf(create.error) : null}</FormError>
      <SubmitButton
        pending={create.isPending || create.isSuccess}
        disabled={!name.trim() || !valid || !!slugError || create.isPending || create.isSuccess}
        className="w-full"
      >
        Create organization
      </SubmitButton>
    </form>
  );
}
