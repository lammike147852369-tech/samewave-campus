import {useEffect, useRef, useState} from 'react';
import type {RoomLine} from '../../lib/api';
import type {AppCtx} from '../../lib/app';
import {useI18n} from '../../i18n';
import {PictureGrid, PicturePicker} from '../../components/Pictures';
import {uploadPicture} from '../../lib/pictures';
import {stamp} from './SquareView';

const POLL_MS = 5000;
const CAMPUS_ROOM = '/square/room';
type Props = {ctx: AppCtx; onProfile: (id: string) => void; path?: string; label?: string; emptyText?: string; inputLabel?: string; placeholder?: string};
/**
 * A shared chat log (the campus room, or an event's group chat). New lines are fetched every few seconds.
 * The campus room also takes one picture per message and has a report button on every message.
 */
export function LiveRoom({ctx, onProfile, path = CAMPUS_ROOM, label, emptyText, inputLabel, placeholder}: Props) {
  const {t} = useI18n();
  const {api, busy, run, notify} = ctx;
  const campusRoom = path === CAMPUS_ROOM;
  const [lines, setLines] = useState<RoomLine[] | null>(null), [text, setText] = useState(''), [files, setFiles] = useState<File[]>([]);
  const [reporting, setReporting] = useState<number | null>(null);
  const lastId = useRef(0), scroller = useRef<HTMLDivElement>(null);
  const merge = (fresh: RoomLine[]) => setLines(old => {
    const seen = new Set((old || []).map(m => m.id));
    return [...(old || []), ...fresh.filter(m => !seen.has(m.id))].sort((a, b) => a.id - b.id);
  });
  useEffect(() => {
    let current = true;
    const load = async () => {
      try {
        const data = await api.request<{messages: RoomLine[]}>(path + (lastId.current ? '?after=' + lastId.current : ''));
        if (!current) return;
        if (data.messages.length) lastId.current = data.messages[data.messages.length - 1].id;
        merge(data.messages);
      } catch (e) {if (current && !lastId.current) {setLines([]); notify(e instanceof Error ? e.message : t.genericError, true);}}
    };
    void load();
    const timer = setInterval(() => void load(), POLL_MS);
    return () => {current = false; clearInterval(timer);};
  }, [path]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {if (scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight;}, [lines?.length]);
  const send = () => run(async () => {
    const picture = campusRoom && files[0] ? (await uploadPicture(api, files[0], t.pictures.tooBig)).id : undefined;
    const result = await api.request<{message: RoomLine}>(path, 'POST', {body: text.trim(), ...(picture ? {picture} : {})});
    merge([result.message]); setText(''); setFiles([]);
  });
  const report = (id: number, form: HTMLFormElement) => run(async () => {
    const data = new FormData(form);
    await api.request(`${CAMPUS_ROOM}/${id}/report`, 'POST', {category: data.get('category'), details: data.get('details') || ''});
    setReporting(null); notify(t.square.reportedMessage);
  });
  return <section className="chat-thread room" aria-label={label || t.square.tabs.room}>
    <div className="chat-messages" ref={scroller} role="log" aria-label={t.square.roomLog}>
      {lines === null ? <p className="small chat-hint">{t.chat.loading}</p> : !lines.length && <p className="small chat-hint">{emptyText || t.square.roomEmpty}</p>}
      {lines?.map(m => <div key={m.id} className={'msg ' + (m.mine ? 'mine' : 'theirs')}>
        {!m.mine && <button className="msg-author" onClick={() => onProfile(m.author.id)}>{m.author.nickname}</button>}
        {m.body && <span className="msg-body">{m.body}</span>}
        {m.picture && <PictureGrid pictures={[m.picture]} label={t.square.messagePicture}/>}
        <span className="msg-foot"><time className="small">{stamp(m.created_at)}</time>
          {campusRoom && !m.mine && <button type="button" className="link-button small" aria-expanded={reporting === m.id}
            onClick={() => setReporting(reporting === m.id ? null : m.id)}>{t.square.report}</button>}</span>
        {reporting === m.id && <form className="msg-report" aria-label={t.square.reportMessage} onSubmit={e => {e.preventDefault(); void report(m.id, e.currentTarget);}}>
          <label className="field"><span>{t.modal.reason}</span>
            <select name="category">{Object.entries(t.modal.reasons).map(([value, reason]) => <option value={value} key={value}>{reason}</option>)}</select></label>
          <label className="field"><span>{t.modal.details}</span><textarea name="details" maxLength={1000}/></label>
          <button className="primary" type="submit" disabled={busy}>{t.modal.submit}</button>
        </form>}
      </div>)}
    </div>
    {campusRoom && files.length > 0 && <div className="room-picture"><PicturePicker files={files} onChange={setFiles} max={1} disabled={busy}/></div>}
    <form className="chat-compose" onSubmit={e => {e.preventDefault(); void send();}}>
      {campusRoom && !files.length && <PicturePicker files={files} onChange={setFiles} max={1} disabled={busy}/>}
      <input aria-label={inputLabel || t.square.roomInput} placeholder={placeholder || t.square.roomPlaceholder} maxLength={300} value={text} onChange={e => setText(e.target.value)} autoComplete="off"/>
      <button className="primary" type="submit" disabled={busy || (!text.trim() && !files.length)}>{t.square.send}</button>
    </form>
  </section>;
}
