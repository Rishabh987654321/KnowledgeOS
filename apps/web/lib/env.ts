/** Server-only settings. Read on use, because Cloudflare fills process.env at request time. */
export function apiInternalUrl(): string {
  const value = process.env.API_INTERNAL_URL;
  if (!value) throw new Error("API_INTERNAL_URL is missing");
  return value;
}
