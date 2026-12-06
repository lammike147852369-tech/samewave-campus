import type {CampusApi, SquarePicture} from './api';

/** Server limits (django_project/campus/pictures.py). The server checks everything again. */
export const MAX_UPLOAD_BYTES = 8 * 1024 * 1024;
export const MAX_POST_PICTURES = 4;
/** Pictures are shrunk in the browser first, to save mobile data; the server makes the final 1600 px view. */
export const SHRINK_TO = 2048;

export function pictureUrl(id: string, size: 'thumb' | 'full' = 'thumb'): string {
  return `/api/v1/square/pictures/${encodeURIComponent(id)}?size=${size}`;
}

/** Width and height that fit inside max x max, never enlarged. */
export function fitWithin(width: number, height: number, max: number): [number, number] {
  const scale = Math.min(1, max / Math.max(width, height));
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
}

/**
 * Shrinks a photo to at most 2048 px as a JPEG before upload. If the browser cannot decode it
 * (for example an unusual format), the original file is sent and the server decides.
 */
export async function shrinkForUpload(file: File): Promise<Blob> {
  try {
    if (typeof createImageBitmap !== 'function') return file;
    const bitmap = await createImageBitmap(file, {imageOrientation: 'from-image'});
    const [width, height] = fitWithin(bitmap.width, bitmap.height, SHRINK_TO);
    const canvas = document.createElement('canvas');
    canvas.width = width; canvas.height = height;
    const context = canvas.getContext('2d');
    if (!context) return file;
    context.drawImage(bitmap, 0, 0, width, height);
    bitmap.close?.();
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.85));
    return blob && blob.size < file.size ? blob : file;
  } catch {
    return file;
  }
}

/** Uploads one picture and returns its id. `tooBig` is the message to show for files over 8 MB. */
export async function uploadPicture(api: CampusApi, file: File, tooBig: string): Promise<SquarePicture> {
  const blob = await shrinkForUpload(file);
  if (blob.size > MAX_UPLOAD_BYTES) throw new Error(tooBig);
  const result = await api.request<{picture: SquarePicture}>('/square/pictures', 'POST', blob);
  return result.picture;
}
