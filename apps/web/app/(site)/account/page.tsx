import type { Metadata } from "next";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { ChangePassword, DeleteAccount } from "@/features/account/account-forms";
import { ApiError, type Schemas } from "@/lib/api/client";
import { serverApi } from "@/lib/api/server";

export const metadata: Metadata = { title: "Account | KnowledgeOS" };

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-4 border-t py-8 md:grid-cols-[14rem_1fr]">
      <h2 className="text-base font-medium">{title}</h2>
      <div className="min-w-0">{children}</div>
    </section>
  );
}

export default async function AccountPage() {
  let me: Schemas["MeOut"];
  let plan: Schemas["DeletionPlan"];
  try {
    [me, plan] = await Promise.all([
      serverApi<Schemas["MeOut"]>("/auth/me"),
      serverApi<Schemas["DeletionPlan"]>("/auth/me/deletion"),
    ]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) redirect("/login");
    throw error;
  }
  return (
    <main className="rise mx-auto w-full max-w-4xl px-4 py-12 md:px-6">
      <h1 className="pb-8 text-[28px] leading-tight font-medium">Account</h1>
      <Part title="Email">
        <p className="break-words">{me.email}</p>
      </Part>
      <Part title="Password">
        <ChangePassword />
      </Part>
      <Part title="Delete account">
        <DeleteAccount plan={plan} />
      </Part>
    </main>
  );
}
