import { TeamPage } from "@/features/team/team-page";
import { serverEnv } from "@/lib/env";

export default function Page() {
  return <TeamPage baseUrl={serverEnv().APP_URL} />;
}
