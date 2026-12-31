import type { Metadata } from "next";
import Link from "next/link";
import { Centered } from "@/components/centered";

export const metadata: Metadata = { title: "Account deleted | KnowledgeOS" };

export default async function GoodbyePage({ searchParams }: PageProps<"/goodbye">) {
  const loginKept = (await searchParams).login === "kept";
  return (
    <Centered
      title={loginKept ? "Your data was deleted" : "Your account was deleted"}
      intro={
        loginKept
          ? "Your login could not be deleted, so your email address is still stored with our login service."
          : "Your login, email address and chats are gone. Stored files are removed within minutes."
      }
    >
      <p>
        {loginKept ? (
          <>
            <Link href="/contact" className="underline underline-offset-4">
              Write to us
            </Link>{" "}
            and it will be done by hand.
          </>
        ) : (
          <Link href="/" className="underline underline-offset-4">
            Go to the home page
          </Link>
        )}
      </p>
    </Centered>
  );
}
