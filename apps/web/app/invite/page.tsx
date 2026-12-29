import { Centered } from "@/components/centered";
import { AcceptInvitation } from "@/features/team/accept-invitation";
import { accessToken } from "@/lib/supabase/server";

export default async function InvitePage() {
  const signedIn = (await accessToken()) !== null;
  return (
    <Centered title="You've been invited">
      <AcceptInvitation signedIn={signedIn} />
    </Centered>
  );
}
