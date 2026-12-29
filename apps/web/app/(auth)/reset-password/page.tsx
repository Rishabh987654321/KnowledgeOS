import type { Metadata } from "next";
import { Centered } from "@/components/centered";
import { setPassword } from "@/features/auth/actions";
import { AuthForm } from "@/features/auth/auth-form";

export const metadata: Metadata = { title: "Choose a new password | KnowledgeOS" };

export default function ResetPasswordPage() {
  return (
    <Centered title="Choose a new password" intro="This logs you out everywhere else.">
      <AuthForm action={setPassword} submit="Save password" askEmail={false} password="new" />
    </Centered>
  );
}
