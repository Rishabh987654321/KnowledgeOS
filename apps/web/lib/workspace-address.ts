/**
 * The only place that knows how an address names an organization. Today that is /org/{slug}. With
 * WORKSPACE_DOMAIN set, {slug}.that-domain names one too. The API still decides who gets in.
 */
const SLUG = /^[a-z0-9](?:[a-z0-9-]{1,38})[a-z0-9]$/;

export function workspacePath(slug: string, page = ""): string {
  return `/org/${slug}${page && `/${page}`}`;
}

/** The slug, or null when the address doesn't name exactly one organization. */
export function workspaceSlug({
  host,
  pathSlug,
  appHost,
  workspaceDomain,
}: {
  host: string;
  pathSlug: string;
  appHost: string;
  workspaceDomain?: string;
}): string | null {
  const inPath = SLUG.test(pathSlug) ? pathSlug : null;
  if (!workspaceDomain || host === appHost) return inPath;
  const suffix = `.${workspaceDomain}`;
  if (!host.endsWith(suffix)) return null;
  const inHost = host.slice(0, -suffix.length);
  // Both are given while pages still live under /org/{slug}. They have to agree.
  return inHost === inPath ? inPath : null;
}
