import {useEffect, useRef, useState} from 'react';
import type {SquareVideo} from '../lib/api';
import {videoUrl} from '../lib/videos';
import {useI18n} from '../i18n';

/** A posted video: the poster shows first and nothing downloads until the student presses play. */
export function VideoPlayer({video, label}: {video: SquareVideo; label: string}) {
  return <div className="post-video">
    <video controls playsInline preload="none" poster={videoUrl(video.id, 'poster')} src={videoUrl(video.id)}
      width={video.width || undefined} height={video.height || undefined} aria-label={label}/>
  </div>;
}

/** Choose one video from the phone's album or camera, with a preview before posting. */
export function VideoPicker({file, onChange, disabled}: {file: File | null; onChange: (file: File | null) => void; disabled?: boolean}) {
  const {t} = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState('');
  useEffect(() => {
    if (!file) {setPreview(''); return;}
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  return <div className="video-picker">
    {file && <div className="video-preview">
      {preview && <video src={preview} controls playsInline muted preload="metadata" aria-label={t.videos.preview}/>}
      <button type="button" className="outline" disabled={disabled} onClick={() => onChange(null)} aria-label={t.videos.remove}>×</button>
    </div>}
    {!file && <label className={'outline picture-add' + (disabled ? ' disabled' : '')}>
      <input ref={input} type="file" accept="video/mp4,video/quicktime,video/webm,video/*" disabled={disabled}
        onChange={e => {onChange(e.target.files?.[0] || null); if (input.current) input.current.value = '';}} aria-label={t.videos.add}/>
      <span aria-hidden="true">{t.videos.add}</span>
    </label>}
  </div>;
}
