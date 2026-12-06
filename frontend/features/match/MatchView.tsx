import type {Suggestion} from '../../lib/api';
import {useI18n} from '../../i18n';
import {ProfileCard} from '../../components/ProfileCard';
import {MatchOrbit} from './MatchOrbit';

type Props = {
  suggestions: Suggestion[]; matches: Suggestion[]; busy: boolean; myName?: string;
  onRefresh: () => void; onOpen: (person: Suggestion) => void; onLike: (person: Suggestion, like: boolean) => void; onMessage: (person: Suggestion) => void;
};
/** Interest matching. The server ranks people by shared interests; nothing here is AI. */
export function MatchView({suggestions, matches, busy, myName, onRefresh, onOpen, onLike, onMessage}: Props) {
  const {t} = useI18n();
  const reason = (person: Suggestion) => person.shared_interests.length
    ? <p className="match-reason">{t.match.shared}{person.shared_interests.map(tag =>
        <span key={tag} className={'tag ' + (person.rare_shared_interests?.includes(tag) ? 'rare' : '')}>{tag}</span>)}
        {!!person.rare_shared_interests?.length && <span className="small"> {t.match.rare}</span>}</p>
    : <p className="match-reason small">{t.match.noneShared}</p>;
  return <>
    <div className="page-heading">
      <div>
        <p className="eyebrow">A LITTLE MORE IN COMMON</p>
        <h1>{t.match.titleBefore}<span className="highlight">{t.match.titleHighlight}</span>{t.match.titleAfter}</h1>
        <p className="subtitle">{t.match.subtitle}</p>
      </div>
      <button className="outline" disabled={busy} onClick={onRefresh}>{t.match.refresh}</button>
    </div>
    {suggestions.length > 0 && <MatchOrbit people={suggestions} myName={myName} onOpen={onOpen}/>}
    {matches.length > 0 && <section className="match-section" aria-label={t.match.mutualTitle}>
      <h2>{t.match.mutualTitle}</h2>
      <div className="info-banner">{t.match.mutualNote}</div>
      <div className="people-grid">{matches.map(p => <ProfileCard profile={p} key={p.id} onOpen={() => onOpen(p)} footer={<>{reason(p)}<button className="primary" disabled={busy} onClick={() => onMessage(p)}>{t.chat.message}</button></>}/>)}</div>
    </section>}
    <section className="match-section" aria-label={t.match.suggestTitle}>
      <h2>{t.match.suggestTitle}</h2>
      <div className="people-grid">{suggestions.map(p => <ProfileCard profile={p} key={p.id} onOpen={() => onOpen(p)} footer={<>
        {reason(p)}
        <button className={p.liked ? 'outline' : 'primary'} disabled={busy} aria-pressed={!!p.liked} onClick={() => onLike(p, !p.liked)}>
          {p.liked ? t.match.liked : t.match.like}
        </button>
      </>}/>)}</div>
      {!suggestions.length && <section className="empty-state"><span>✳</span><h2>{t.match.emptyTitle}</h2><p>{t.match.emptyText}</p></section>}
    </section>
    <p className="small">{t.match.privacy}</p>
  </>;
}
