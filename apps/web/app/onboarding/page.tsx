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
      <form action={logOut}>
        <button className="text-text-muted underline underline-offset-4">Log out</button>
      </form>
    </Centered>
  );
}

export const dynamic = "force-dynamic";
