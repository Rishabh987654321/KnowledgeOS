"use client";

import { createContext, useContext } from "react";
import type { Schemas, Workspace } from "@/lib/api/client";

type Value = { workspace: Workspace; me: Schemas["MeOut"]; isAdmin: boolean };

export const WorkspaceContext = createContext<Value | null>(null);

/** Roles here only decide what to show. The API checks them again on every request. */
export function useWorkspace(): Value {
  const value = useContext(WorkspaceContext);
  if (!value) throw new Error("useWorkspace needs a WorkspaceShell");
  return value;
}
