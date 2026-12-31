import Link from "next/link";
import { Centered } from "@/components/centered";
import { logOut } from "@/features/auth/actions";
import { CreateOrganization } from "@/features/organizations/create-organization";
import { serverEnv } from "@/lib/env";

export default function OnboardingPage() {
  return (
    <Centered
      title="Create an organization"
      intro="Your team's documents and questions stay private to it. If you were invited to one, open your invitation link instead."
    >
      <CreateOrganization baseUrl={serverEnv().APP_URL} />
      <form action={logOut} className="flex gap-6 text-text-muted">
        <button className="underline underline-offset-4">Log out</button>
        <Link href="/account" className="underline underline-offset-4">
          Account
        </Link>
      </form>
    </Centered>
  );
}

export const dynamic = "force-dynamic";
