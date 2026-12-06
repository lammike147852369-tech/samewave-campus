import {useEffect, useRef, useState} from 'react';
import type {SquarePicture} from '../lib/api';
import {pictureUrl} from '../lib/pictures';
import {useI18n} from '../i18n';

/** Thumbnails of a post's or message's pictures; tapping one opens the full view. */
export function PictureGrid({pictures, label}: {pictures: SquarePicture[]; label: string}) {
  const {t} = useI18n();
  const [open, setOpen] = useState<SquarePicture | null>(null);
  if (!pictures.length) return null;
  return <>
    <div className={'picture-grid count-' + pictures.length} role="group" aria-label={label}>
      {pictures.map((picture, i) => <button type="button" key={picture.id} className="picture-thumb" onClick={() => setOpen(picture)}
        aria-label={t.pictures.open(i + 1, pictures.length)}>
        <img src={pictureUrl(picture.id)} alt="" loading="lazy" width={picture.width} height={picture.height}/>
      </button>)}
    </div>
    {open && <PictureViewer picture={open} onClose={() => setOpen(null)}/>}
  </>;
}

/** Full-size view (about 1600 px) on top of the page. Escape or the close button closes it. */
function PictureViewer({picture, onClose}: {picture: SquarePicture; onClose: () => void}) {
  const {t} = useI18n();
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const key = (e: KeyboardEvent) => {if (e.key === 'Escape') onClose();};
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [onClose]);
  return <div className="picture-viewer" role="dialog" aria-modal="true" aria-label={t.pictures.viewer} onClick={onClose}>
    <img src={pictureUrl(picture.id, 'full')} alt="" width={picture.width} height={picture.height} onClick={e => e.stopPropagation()}/>
    <button ref={close} type="button" className="outline" onClick={onClose}>{t.pictures.close}</button>
  </div>;
}

/** Choose pictures from the phone's album or camera (the browser offers both), with previews. */
export function PicturePicker({files, onChange, max, disabled}: {files: File[]; onChange: (files: File[]) => void; max: number; disabled?: boolean}) {
  const {t} = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const [previews, setPreviews] = useState<string[]>([]);
  useEffect(() => {
    const urls = files.map(file => URL.createObjectURL(file));
    setPreviews(urls);
    return () => urls.forEach(url => URL.revokeObjectURL(url));
  }, [files]);
  const add = (chosen: FileList | null) => {
    if (!chosen) return;
    onChange([...files, ...Array.from(chosen)].slice(0, max));
    if (input.current) input.current.value = '';
  };
  return <div className="picture-picker">
    {files.length > 0 && <ul className="picture-previews" aria-label={t.pictures.chosen(files.length, max)}>
      {files.map((file, i) => <li key={i + file.name}>
        {previews[i] && <img src={previews[i]} alt=""/>}
        <button type="button" className="outline" disabled={disabled} onClick={() => onChange(files.filter((_, j) => j !== i))}
          aria-label={t.pictures.remove(i + 1)}>×</button>
      </li>)}
    </ul>}
    <label className={'outline picture-add' + (disabled || files.length >= max ? ' disabled' : '')}>
      <input ref={input} type="file" accept="image/*" multiple={max > 1} disabled={disabled || files.length >= max}
        onChange={e => add(e.target.files)} aria-label={max > 1 ? t.pictures.addMany(max) : t.pictures.addOne}/>
      <span aria-hidden="true">{max > 1 ? t.pictures.addMany(max) : t.pictures.addOne}</span>
    </label>
  </div>;
}
