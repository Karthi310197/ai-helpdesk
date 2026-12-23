export const MAX_ATTACHMENTS = 5;
export const MAX_ATTACHMENT_BYTES = 5_000_000;
export const ACCEPT = "image/png,image/jpeg,image/webp";
const ALLOWED_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** An error message, or null when the files look fine. */
export function checkFiles(files: File[], alreadyHave: number): string | null {
  if (alreadyHave + files.length > MAX_ATTACHMENTS) {
    return `You can attach at most ${MAX_ATTACHMENTS} images.`;
  }
  for (const file of files) {
    if (!ALLOWED_TYPES.has(file.type)) return `${file.name}: only PNG, JPEG and WebP images are allowed.`;
    if (file.size > MAX_ATTACHMENT_BYTES) return `${file.name}: images can be at most 5 MB.`;
  }
  return null;
}