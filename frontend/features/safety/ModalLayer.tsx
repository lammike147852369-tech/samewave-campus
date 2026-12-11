import {useEffect, useRef, type RefObject} from 'react';
import type {PublicProfile} from '../../lib/api';
import {useI18n} from '../../i18n';
import {ProfileCard} from '../../components/ProfileCard';

export type Modal = {kind: 'profile'; person: PublicProfile} | {kind: 'report'; person: PublicProfile} | {kind: 'delete'} | null;
type Props = {
  modal: Modal; busy: boolean; busyRef: RefObject<boolean>;
  onClose: () => void; onReportForm: (person: PublicProfile) => void;
  onDelete: () => void; onBlock: (person: PublicProfile) => void;
  onFollow?: (person: PublicProfile, follow: boolean) => void; onMessage?: (person: PublicProfile) => void;
  onReport: (person: PublicProfile, category: FormDataEntryValue | null, details: FormDataEntryValue | null) => void;
};
/** Dialogs for viewing, blocking, reporting and account deletion, with keyboard focus kept inside. */
export function ModalLayer({modal, busy, busyRef, onClose, onReportForm, onDelete, onBlock, onReport, onFollow, onMessage}: Props) {
  const {t} = useI18n();
  const dialogRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!modal) return;
    const previous = document.activeElement as HTMLElement | null;
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    dialogRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busyRef.current) {event.preventDefault(); onClose();}
      if (event.key !== 'Tab') return;
      const items = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [href]') || []);
      const first = items[0], last = items[items.length - 1];
      if (!first) {event.preventDefault(); return;}
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialogRef.current)) {event.preventDefault(); last.focus();}
      else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialogRef.current)) {event.preventDefault(); first.focus();}
    };
    document.addEventListener('keydown', onKey);
    return () => {document.removeEventListener('keydown', onKey); document.body.style.overflow = oldOverflow; previous?.focus();};
  }, [modal]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!modal) return null;
  const label = modal.kind === 'delete' ? t.modal.deleteAria : modal.kind === 'report' ? t.modal.reportAria : t.modal.profileAria;
  return <div className="modal-backdrop">
    <section ref={dialogRef} tabIndex={-1} className="live-dialog" role="dialog" aria-modal="true" aria-label={label}>
      <button className="icon close" disabled={busy} onClick={onClose} aria-label={t.modal.close}>×</button>
      {modal.kind === 'delete' ? <>
        <h2>{t.modal.deleteTitle}</h2>
        <p>{t.modal.deleteText}</p>
        <button className="danger" disabled={busy} onClick={onDelete}>{t.modal.deleteConfirm}</button>
      </> : modal.kind === 'profile' ? <>
        <ProfileCard profile={modal.person}/>
        {onFollow && <div className="button-row">
          <button className={modal.person.following ? 'outline' : 'primary'} disabled={busy} aria-pressed={!!modal.person.following}
            onClick={() => onFollow(modal.person, !modal.person.following)}>{modal.person.following ? t.match.liked : t.match.like}</button>
          {modal.person.mutual && onMessage && <button className="primary" disabled={busy} onClick={() => onMessage(modal.person)}>{t.chat.message}</button>}
        </div>}
        <div className="button-row">
          <button className="danger" disabled={busy} onClick={() => onBlock(modal.person)}>{t.modal.block}</button>
          <button className="outline" onClick={() => onReportForm(modal.person)}>{t.modal.report}</button>
        </div>
      </> : <form onSubmit={e => {e.preventDefault(); const data = new FormData(e.currentTarget); onReport(modal.person, data.get('category'), data.get('details'));}}>
        <fieldset disabled={busy}>
          <h2>{t.modal.report}</h2>
          <label className="field"><span>{t.modal.reason}</span>
            <select name="category">{Object.entries(t.modal.reasons).map(([value, text]) => <option value={value} key={value}>{text}</option>)}</select>
          </label>
          <label className="field"><span>{t.modal.details}</span><textarea name="details" maxLength={1000}/></label>
          <button className="primary" type="submit">{t.modal.submit}</button>
        </fieldset>
      </form>}
    </section>
  </div>;
}
