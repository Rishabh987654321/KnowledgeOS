import type { Metadata } from "next";
import { Centered, TextLink } from "@/components/centered";
import { signUp } from "@/features/auth/actions";
import { AuthForm } from "@/features/auth/auth-form";
import { signupGate } from "@/features/auth/signup-gate";

export const metadata: Metadata = { title: "Sign up | KnowledgeOS" };

export default async function SignupPage({ searchParams }: PageProps<"/signup">) {
  const invited = (await searchParams).next === "/invite";
  const gate = signupGate();
  if (gate === "closed") {
    return (
      <Centered title="Sign-up is closed" intro="No new accounts can be made right now.">
        <p className="text-text-muted">
          Already have an account?{" "}
          <TextLink href={invited ? "/login?next=/invite" : "/login"}>Log in</TextLink>
        </p>
      </Centered>
    );
  }
  return (
    <Centered
      title="Create your account"
      intro={invited && "Use the email address that was invited."}
    >
      <AuthForm
        action={signUp}
        submit="Sign up"
        password="new"
        askCode={gate === "code"}
        next={invited ? "/invite" : undefined}
        done={
          invited
            ? "Open the link we sent to confirm your address, then open your invitation link again."
            : "Open the link we sent to confirm your address. If you already have an account, log in instead."
        }
      />
      <p className="text-xs text-text-muted">
        By signing up you agree to the <TextLink href="/terms">terms of use</TextLink>. The{" "}
        <TextLink href="/privacy">privacy notice</TextLink> says what happens to your data.
      </p>
      <p className="text-text-muted">
        Already have an account?{" "}
        <TextLink href={invited ? "/login?next=/invite" : "/login"}>Log in</TextLink>
      </p>
    </Centered>
  );
}
