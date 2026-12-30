"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { FormError } from "@/components/form";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { logOut } from "@/features/auth/actions";
import { api, ApiError, messageOf, type Workspace } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import { workspacePath } from "@/lib/workspace-address";

const STORE = "invitation";
const size = "h-11 md:h-9";

/**
 * The token arrives after the "#", which browsers never send to a server. It is kept for this tab
 * only, so it survives logging in.
 */
export function AcceptInvitation({ signedIn }: { signedIn: boolean }) {
  const router = useRouter();
  const [token, setToken] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    const fromLink = window.location.hash.slice(1);
    if (fromLink) {
      sessionStorage.setItem(STORE, fromLink);
      window.history.replaceState(null, "", "/invite");
    }
    // eslint-disable-next-line react-hooks/set-state-in-effect -- only the browser knows the hash
    setToken(fromLink || sessionStorage.getItem(STORE));
  }, []);

  const accept = useMutation({
    mutationFn: () => api<Workspace>("/invitations/accept", "POST", { token }),
    onSuccess: (org) => {
      sessionStorage.removeItem(STORE);
      router.push(workspacePath(org.slug));
    },
  });

  if (token === undefined) return <Skeleton className="h-11" />;
  if (!token) {
    return <p className="text-text-muted">Open the full invitation link you were sent.</p>;
  }
  if (!signedIn) {
    return (
      <div className="space-y-4">
        <p className="text-text-muted">
          Log in or sign up with the email address that was invited.
        </p>
        <div className="flex gap-3">
          <Link href="/login?next=/invite" className={cn(buttonVariants(), size)}>
            Log in
          </Link>
          <Link
            href="/signup?next=/invite"
            className={cn(buttonVariants({ variant: "outline" }), size)}
          >
            Sign up
          </Link>
        </div>
      </div>
    );
  }
  const wrongAccount = (accept.error as ApiError | null)?.code === "invitation_email_mismatch";
  return (
    <div className="space-y-4">
      <FormError>{accept.error && messageOf(accept.error)}</FormError>
      <Button
        className={size}
        disabled={accept.isPending || accept.isSuccess}
        onClick={() => accept.mutate()}
      >
        Join organization
      </Button>
      {wrongAccount && (
        <form action={logOut}>
          <Button type="submit" variant="outline" className={size}>
            Log out to switch account
          </Button>
        </form>
      )}
    </div>
  );
}
