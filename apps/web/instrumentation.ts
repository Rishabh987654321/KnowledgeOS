import { apiInternalUrl } from "@/lib/env";

/** Runs once when the server starts, so a missing setting stops it straight away. */
export function register() {
  apiInternalUrl();
}
