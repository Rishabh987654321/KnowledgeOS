import { Centered } from "@/components/centered";
import { HealthStatus } from "@/features/health/health-status";

export default function StatusPage() {
  return (
    <Centered title="System status">
      <HealthStatus />
    </Centered>
  );
}
