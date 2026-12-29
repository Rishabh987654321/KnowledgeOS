import type { ComponentProps, ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

/** 44px on touch screens, tighter with a mouse. */
export const controlSize = "h-11 md:h-9";

export function Field({
  label,
  hint,
  error,
  id,
  className,
  ...props
}: ComponentProps<"input"> & { label: string; id: string; hint?: ReactNode; error?: string }) {
  const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ");
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        name={id}
        className={cn(controlSize, className)}
        aria-describedby={described || undefined}
        aria-invalid={error ? true : undefined}
        {...props}
      />
      {hint && (
        <p id={`${id}-hint`} className="text-xs text-text-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="text-xs text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

export function Select({ label, id, ...props }: ComponentProps<"select"> & { label: string; id: string }) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <select
        id={id}
        name={id}
        className={cn(
          controlSize,
          "w-full rounded-lg border border-border-control bg-surface px-2.5 outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
        )}
        {...props}
      />
    </div>
  );
}

export function FormError({ children }: { children?: ReactNode }) {
  return (
    <p role="alert" className={children ? "text-danger" : "sr-only"}>
      {children}
    </p>
  );
}

export function SubmitButton({
  pending,
  className,
  ...props
}: ComponentProps<typeof Button> & { pending?: boolean }) {
  return (
    <Button
      type="submit"
      disabled={pending}
      className={cn(controlSize, className)}
      aria-busy={pending}
      {...props}
    />
  );
}
