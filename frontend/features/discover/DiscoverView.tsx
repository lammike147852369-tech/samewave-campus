import {useState} from 'react';
import type {PublicProfile, Suggestion} from '../../lib/api';
import {MatchView} from '../match/MatchView';
import type {AppCtx} from '../../lib/app';
import {NearbyView} from '../nearby/NearbyView';
import {useI18n} from '../../i18n';
import {ProfileCard} from '../../components/ProfileCard';

export type DiscoverTab = 'match' | 'all' | 'nearby';
type Props = {
  ctx: AppCtx; people: PublicProfile[]; hasMore: boolean; busy: boolean; onRefresh: () => void; onMore: () => void; onOpen: (person: PublicProfile) => void;
  suggestions: Suggestion[]; matches: Suggestion[]; onMatchRefresh: () => void; onLike: (person: PublicProfile, like: boolean) => void; onMessage: (person: PublicProfile) => void;
  tab: DiscoverTab; onTab: (tab: DiscoverTab) => void;
};
/** Discover = For you (interest matching, likes, mutual matches) + Everyone (search) + Nearby, one tab since 2026-12-11. */
export function DiscoverView({ctx, people, hasMore, busy, onRefresh, onMore, onOpen, suggestions, matches, onMatchRefresh, onLike, onMessage, tab, onTab}: Props) {
  const {t} = useI18n();
  const [search, setSearch] = useState('');
  const shown = people.filter(p => [p.nickname, ...(p.interests || [])].join(' ').toLowerCase().includes(search.toLowerCase()));
  return <>
    <div className="page-heading">
      <div>
        <h1>{t.discover.titleBefore}<span className="highlight">{t.discover.titleHighlight}</span>{t.discover.titleAfter}</h1>
        <p className="subtitle">{t.discover.subtitle}</p>
      </div>
      <div className="segmented" role="tablist" aria-label={t.nav.discover}>
        {(['match', 'all', 'nearby'] as const).map(key => <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'active' : ''} onClick={() => onTab(key)}>{t.discover.tabs[key]}</button>)}
      </div>
    </div>
    {tab === 'match' ? <MatchView suggestions={suggestions} matches={matches} busy={busy} myName={ctx.me?.profile.nickname}
      onRefresh={onMatchRefresh} onOpen={onOpen} onLike={onLike} onMessage={onMessage}/>
    : tab === 'nearby' ? <NearbyView ctx={ctx} onProfile={onOpen}/> : <>
    <button className="outline" disabled={busy} onClick={onRefresh}>{t.discover.refresh}</button>
    <label className="field search-field"><span>{t.discover.search}</span>
      <input type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder={t.discover.searchPlaceholder}/>
    </label>
    <div className="people-grid">{shown.map(p => <ProfileCard profile={p} key={p.id} onOpen={() => onOpen(p)} footer={<>
      <button className={p.following ? 'outline' : 'primary'} disabled={busy} aria-pressed={!!p.following} onClick={() => onLike(p, !p.following)}>{p.following ? t.match.liked : t.match.like}</button>
      {p.mutual && <button className="primary" disabled={busy} onClick={() => onMessage(p)}>{t.chat.message}</button>}
    </>}/>)}</div>
    {!people.length && <section className="empty-state"><span>∿</span><h2>{t.discover.emptyTitle}</h2><p>{t.discover.emptyText}</p></section>}
    {hasMore && <button className="outline" disabled={busy} onClick={onMore}>{t.discover.more}</button>}
    </>}
  </>;
}
