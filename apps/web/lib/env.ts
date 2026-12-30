/** Server-only settings. Read on use, because Cloudflare fills process.env at request time. */
const NAMES = [
  "API_INTERNAL_URL",
  "APP_URL",
  "STORAGE_URL",
  "SUPABASE_URL",
  "SUPABASE_PUBLISHABLE_KEY",
] as const;

export type ServerEnv = Record<(typeof NAMES)[number], string>;

export function serverEnv(): ServerEnv {
  const missing = NAMES.filter((name) => !process.env[name]);
  if (missing.length > 0) throw new Error(`Missing settings: ${missing.join(", ")}`);
  return Object.fromEntries(NAMES.map((name) => [name, process.env[name]])) as ServerEnv;
}
