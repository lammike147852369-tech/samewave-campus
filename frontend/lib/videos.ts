import {ApiError, type CampusApi, type SquareVideo} from './api';

/** Server limits (django_project/campus/videos.py). The server checks everything again. */
export const MAX_VIDEO_BYTES = 50 * 1024 * 1024;
export const VIDEO_PIECE_BYTES = 4 * 1024 * 1024;
export const MAX_VIDEO_SECONDS = 60;
const POLL_EVERY_MS = 2000, POLL_FOR_MS = 20 * 60 * 1000, MAX_TRIES = 4;

export type VideoProgress = {stage: 'uploading'; percent: number} | {stage: 'processing'};
export type VideoMessages = {tooBig: string; tooLong: string; failed: string};
type Helpers = {wait?: (ms: number) => Promise<void>; measure?: (file: File) => Promise<number | null>};

export function videoUrl(id: string, kind: 'video' | 'poster' = 'video'): string {
  return `/api/v1/square/videos/${encodeURIComponent(id)}/file?kind=${kind}`;
}

const sleep = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms));

/** The clip's length in seconds as the browser reads it, or null if it cannot tell (the server checks anyway). */
export function readDuration(file: File, timeoutMs = 5000): Promise<number | null> {
  return new Promise(resolve => {
    if (typeof document === 'undefined' || typeof URL.createObjectURL !== 'function') return resolve(null);
    const video = document.createElement('video'), url = URL.createObjectURL(file);
    const finish = (value: number | null) => {clearTimeout(timer); URL.revokeObjectURL(url); video.removeAttribute('src'); resolve(value);};
    const timer = setTimeout(() => finish(null), timeoutMs);
    video.preload = 'metadata';
    video.onloadedmetadata = () => finish(Number.isFinite(video.duration) ? video.duration : null);
    video.onerror = () => finish(null);
    video.src = url;
  });
}

/**
 * Uploads a video in pieces of at most 4 MB, then waits while the server re-encodes it.
 * A failed piece is retried from the position the server confirmed, so a shaky mobile
 * connection does not restart the whole upload. Resolves with the ready video.
 */
export async function uploadVideo(api: CampusApi, file: File, messages: VideoMessages,
  onProgress: (progress: VideoProgress) => void = () => {}, helpers: Helpers = {}): Promise<SquareVideo> {
  const wait = helpers.wait || sleep, measure = helpers.measure || readDuration;
  if (file.size > MAX_VIDEO_BYTES) throw new Error(messages.tooBig);
  const seconds = await measure(file);
  if (seconds !== null && seconds > MAX_VIDEO_SECONDS + 0.5) throw new Error(messages.tooLong);
  const started = await api.request<{video: SquareVideo; chunk_bytes?: number}>('/square/videos', 'POST', {size: file.size});
  const id = started.video.id, piece = Math.min(started.chunk_bytes || VIDEO_PIECE_BYTES, VIDEO_PIECE_BYTES);
  let offset = 0, tries = 0;
  onProgress({stage: 'uploading', percent: 0});
  while (offset < file.size) {
    try {
      const sent = await api.request<{video: SquareVideo}>(`/square/videos/${id}/chunk?offset=${offset}`, 'POST',
        file.slice(offset, offset + piece, 'application/octet-stream'));
      offset = sent.video.received ?? offset + piece; tries = 0;
    } catch (error) {
      const resumable = !(error instanceof ApiError) || error.status === 409 || error.status >= 500;
      if (!resumable || ++tries >= MAX_TRIES) throw error;
      await wait(1000 * tries);
      const known = await api.request<{video: SquareVideo}>(`/square/videos/${id}`);  // where the server really is
      if (known.video.status !== 'uploading') throw error;
      offset = known.video.received ?? offset;
    }
    onProgress({stage: 'uploading', percent: Math.min(100, Math.round(offset * 100 / file.size))});
  }
  let video = (await api.request<{video: SquareVideo}>(`/square/videos/${id}/complete`, 'POST', {})).video;
  const deadline = Date.now() + POLL_FOR_MS;
  while (video.status === 'processing') {
    onProgress({stage: 'processing'});
    if (Date.now() > deadline) throw new Error(messages.failed);
    await wait(POLL_EVERY_MS);
    video = (await api.request<{video: SquareVideo}>(`/square/videos/${id}`)).video;
  }
  if (video.status !== 'ready') throw new Error(video.error || messages.failed);
  return video;
}
