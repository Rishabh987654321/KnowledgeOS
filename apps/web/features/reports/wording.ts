import type { AuditEntry } from "./api";

/** The areas the log can be narrowed to. The API knows them by the first part of each action. */
export const AREAS: Record<string, string> = {
  document: "Documents",
  collection: "Collections",
  member: "Members",
  invitation: "Invitations",
  ownership: "Ownership",
  organization: "Organization",
};

const LEVELS: Record<string, string> = { read: "read", write: "write", manage: "manage" };

/** What happened, in words. `{name}` is the document, collection or person it happened to. */
export function describe({ action, target_name, target_type, details }: AuditEntry): string {
  const name = target_name ? `“${target_name}”` : `a ${target_type ?? "record"}`;
  const person = details.person ?? "someone who has left";
  switch (action) {
    case "organization.created":
      return "Created the organization";
    case "organization.renamed":
      return "Renamed the organization";
    case "ownership.transferred":
      return `Made ${target_name ?? "someone who has left"} the owner`;
    case "member.role_changed":
      return `Changed the role of ${target_name ?? "someone who has left"} from ${details.from} to ${details.to}`;
    case "member.removed":
      return `Removed ${target_name ?? "someone"} (${details.role})`;
    case "member.left":
      return `Deleted their account and left (${details.role})`;
    case "invitation.created":
      return `Invited someone as ${details.role}`;
    case "invitation.revoked":
      return "Withdrew an invitation";
    case "invitation.accepted":
      return "Accepted an invitation";
    case "collection.created":
      return `Created the collection ${name}`;
    case "collection.updated":
      return `Changed the collection ${name}`;
    case "collection.deleted":
      return "Deleted a collection";
    case "collection.access_granted":
      return `Gave ${person} ${LEVELS[details.level] ?? ""} access to ${name}`;
    case "collection.access_revoked":
      return `Removed ${person} from ${name}`;
    case "document.uploaded":
      return `Uploaded ${name}`;
    case "document.replaced":
      return `Uploaded a new version of ${name}`;
    case "document.version_activated":
      return `Switched ${name} to version ${details.version}`;
    case "document.reindexed":
      return `Reindexed ${name}`;
    case "document.retried":
      return `Tried ${name} again`;
    case "document.deleted":
      return "Deleted a document";
    default:
      return action;
  }
}
