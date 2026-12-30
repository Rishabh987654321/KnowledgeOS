import { api, ApiError, type Schemas } from "@/lib/api/client";

type Started = Schemas["UploadStarted"];

export const ACCEPTED = ".pdf,.docx,.xlsx,.txt,.md,.markdown";

/** Straight to storage. XMLHttpRequest, because fetch can't report upload progress. */
function put(upload: Started, file: File, onProgress: (percent: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("PUT", upload.upload_url);
    for (const [name, value] of Object.entries(upload.headers)) request.setRequestHeader(name, value);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    const fail = () =>
      reject(new ApiError(request.status, "upload_failed", "The upload was interrupted. Try again"));
    request.onload = () => (request.status < 300 ? resolve() : fail());
    request.onerror = fail;
    request.send(file);
  });
}

/** Whether the same upload can be tried again, rather than starting over. */
function resumable(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 0 || error.status >= 500 || error.code === "upload_missing")
  );
}

/** One file. Calling run() again after a failure continues the same upload where it can, so a
 * retry doesn't use up a second place in the document limit. */
export class FileUpload {
  private started?: Started;

  constructor(
    private readonly slug: string,
    private readonly target: { collectionId: string } | { documentId: string },
    readonly file: File,
  ) {}

  async run(onProgress: (percent: number) => void): Promise<void> {
    if (this.file.size === 0) throw new ApiError(422, "empty_file", "This file is empty");
    const documents = `/orgs/${this.slug}/documents`;
    const file = { filename: this.file.name, size_bytes: this.file.size };
    if (!this.started || new Date(this.started.expires_at) <= new Date()) {
      this.started =
        "documentId" in this.target
          ? await api<Started>(`${documents}/${this.target.documentId}/uploads`, "POST", file)
          : await api<Started>(`${documents}/uploads`, "POST", {
              ...file,
              collection_id: this.target.collectionId,
            });
    }
    await put(this.started, this.file, onProgress);
    try {
      await api(`${documents}/uploads/${this.started.version_id}/complete`, "POST");
    } catch (error) {
      if (!resumable(error)) this.started = undefined;
      throw error;
    }
  }
}

/** Trying again can't help with a file that is the wrong type or too large. */
export function canRetry(error: unknown): boolean {
  return !(error instanceof ApiError && [413, 415, 422].includes(error.status));
}
