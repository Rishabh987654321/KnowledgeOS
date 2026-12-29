import type { Metadata } from "next";
import { Centered, TextLink } from "@/components/centered";
import { requestReset } from "@/features/auth/actions";
import { AuthForm } from "@/features/auth/auth-form";

export const metadata: Metadata = { title: "Reset password | KnowledgeOS" };

export default async function ForgotPasswordPage({ searchParams }: PageProps<"/forgot-password">) {
  const expired = (await searchParams).notice === "expired";
  return (
    <Centered
      title="Reset your password"
      intro={
        expired
          ? "That link has expired or was opened in a different browser. Ask for a new one here."
          : "We'll email you a link to choose a new one."
      }
    >
      <AuthForm
        action={requestReset}
        submit="Send reset link"
        done="If that address has an account, a reset link is on its way. Open it in this browser."
      />
      <p className="text-text-muted">
        <TextLink href="/login">Back to log in</TextLink>
      </p>
    </Centered>
  );
}
