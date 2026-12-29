import type { Metadata } from "next";
import { Centered, TextLink } from "@/components/centered";
import { logIn } from "@/features/auth/actions";
import { AuthForm } from "@/features/auth/auth-form";

export const metadata: Metadata = { title: "Log in | KnowledgeOS" };

export default async function LoginPage({ searchParams }: PageProps<"/login">) {
  const { next, notice } = await searchParams;
  const invited = next === "/invite";
  return (
    <Centered
      title="Log in"
      intro={
        notice === "confirm"
          ? "If you just confirmed your email, log in to continue."
          : invited && "Log in with the email address that was invited."
      }
    >
      <AuthForm
        action={logIn}
        submit="Log in"
        password="current"
        next={invited ? "/invite" : undefined}
      />
      <p className="text-text-muted">
        <TextLink href="/forgot-password">Forgot your password?</TextLink>
      </p>
      <p className="text-text-muted">
        New here? <TextLink href={invited ? "/signup?next=/invite" : "/signup"}>Sign up</TextLink>
      </p>
    </Centered>
  );
}
