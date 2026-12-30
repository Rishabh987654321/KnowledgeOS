/** Why a document failed, and what to do. The codes come from the worker. */
const REASONS: Record<string, string> = {
  damaged_file: "This file is damaged or incomplete. Save it again and upload the new copy.",
  encrypted_file: "This file has a password. Remove the password and upload it again.",
  scanned_pdf_unsupported:
    "This PDF holds pictures of pages, not text. Upload a version with selectable text.",
  empty_document: "There is no text in this file.",
  unknown_encoding: "The text in this file can't be read. Save it as UTF-8 and upload it again.",
  file_too_complex: "This file needs too much memory to read. Split it or simplify it.",
  parse_timeout: "This file took too long to read. Split it into smaller files.",
  malware_found: "This file looks harmful, so it was not read.",
  document_too_long: "This document is too long. Split it into smaller files.",
};

/** The file is fine and the trouble was ours, so the same file may work next time. */
export function canTryAgain(code: string | null): boolean {
  return !((code ?? "") in REASONS);
}

export function failureReason(code: string | null): string {
  return REASONS[code ?? ""] ?? "Something went wrong on our side. The file is fine: try again.";
}
