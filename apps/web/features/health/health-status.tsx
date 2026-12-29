"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";

async function check(path: string): Promise<true> {
  const response = await fetch(`/api/v1/health/${path}`);
  if (!response.ok) throw new Error(`Health check failed: ${response.status}`);
  return true;
}

function useHealth(path: "live" | "ready") {
  return useQuery({
    queryKey: ["health", path],
    queryFn: () => check(path),
    refetchInterval: 10_000,
    retry: false,
  });
}

const STATES = {
  pending: { icon: LoaderCircle, label: "Checking", className: "text-text-muted" },
  success: { icon: CircleCheck, label: "Working", className: "text-success" },
  error: { icon: CircleAlert, label: "Not responding", className: "text-danger" },
};

function Row({ name, status }: { name: string; status: keyof typeof STATES }) {
  const { icon: Icon, label, className } = STATES[status];
  return (
    <div className="flex items-center justify-between px-4 py-3">
      <dt>{name}</dt>
      <dd className={`flex items-center gap-2 ${className}`}>
        <Icon
          aria-hidden
          size={20}
          strokeWidth={1.5}
          className={status === "pending" ? "animate-spin" : undefined}
        />
        {label}
      </dd>
    </div>
  );
}

export function HealthStatus() {
  const api = useHealth("live");
  const database = useHealth("ready");
  const failed = api.isError || database.isError;

  return (
    <section aria-labelledby="status-heading" className="space-y-3">
      <h2 id="status-heading" className="text-base font-medium">
        System status
      </h2>
      <dl aria-live="polite" className="divide-y rounded-xl border bg-surface">
        <Row name="API" status={api.status} />
        <Row name="Database" status={database.status} />
      </dl>
      {failed && (
        <div className="flex items-center justify-between gap-4">
          <p className="text-text-muted">
            {api.isError
              ? "The API isn't answering. Check that it is running, then try again."
              : "The API is running but can't reach the database."}
          </p>
          <Button
            className="h-11 md:h-9"
            onClick={() => {
              void api.refetch();
              void database.refetch();
            }}
          >
            Check again
          </Button>
        </div>
      )}
    </section>
  );
}
