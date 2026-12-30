/**
 * What a page may load and talk to. If someone ever got a script into a page, this stops it from
 * running, and from sending anything to another site.
 */
export function contentPolicy({
  nonce,
  storageUrl,
  https,
  development,
}: {
  /** Random for each page. Only scripts and styles that carry it run. */
  nonce: string;
  /** Files are uploaded straight to storage. */
  storageUrl: string;
  https: boolean;
  development: boolean;
}): string {
  // The development server injects its own styles and evaluates code to show better errors.
  const script = development ? "'unsafe-eval'" : "";
  const style = development ? "'unsafe-inline'" : `'nonce-${nonce}'`;
  return [
    "default-src 'none'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic' ${script}`.trim(),
    `style-src 'self' ${style}`,
    // Menus and dialogs are placed with style attributes. They can't load or run anything.
    "style-src-attr 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    `connect-src 'self' ${new URL(storageUrl).origin}`,
    "manifest-src 'self'",
    "form-action 'self'",
    "base-uri 'none'",
    "frame-ancestors 'none'",
    ...(https ? ["upgrade-insecure-requests"] : []),
  ].join("; ");
}
