import { AuditLog } from "@/features/reports/audit-log";
import { GeneralSettings } from "@/features/workspace/general-settings";

export default function Page() {
  return (
    <>
      <GeneralSettings />
      <AuditLog />
    </>
  );
}
