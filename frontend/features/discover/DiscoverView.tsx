import {useState} from 'react';
import type {PublicProfile} from '../../lib/api';
import type {AppCtx} from '../../lib/app';
import {NearbyView} from '../nearby/NearbyView';
import {useI18n} from '../../i18n';
import {ProfileCard} from '../../components/ProfileCard';

type Props = {ctx: AppCtx; people: PublicProfile[]; hasMore: boolean; busy: boolean; onRefresh: () => void; onMore: () => void; onOpen: (person: PublicProfile) => void};
export function DiscoverView({ctx, people, hasMore, busy, onRefresh, onMore, onOpen}: Props) {
  const {t} = useI18n();
  const [search, setSearch] = useState('');
  const [tab, setTab] = useState<'all' | 'nearby'>('all');
  const shown = people.filter(p => [p.nickname, ...(p.interests || [])].join(' ').toLowerCase().includes(search.toLowerCase()));
  return <>
    <div className="page-heading">
      <div>
        <h1>{t.discover.titleBefore}<span className="highlight">{t.discover.titleHighlight}</span>{t.discover.titleAfter}</h1>
        <p className="subtitle">{t.discover.subtitle}</p>
      </div>
      <div className="segmented" role="tablist" aria-label={t.nav.discover}>
        {(['all', 'nearby'] as const).map(key => <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'active' : ''} onClick={() => setTab(key)}>{t.discover.tabs[key]}</button>)}
      </div>
    </div>
    {tab === 'nearby' ? <NearbyView ctx={ctx} onProfile={onOpen}/> : <>
    <button className="outline" disabled={busy} onClick={onRefresh}>{t.discover.refresh}</button>
    <label className="field search-field"><span>{t.discover.search}</span>
      <input type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder={t.discover.searchPlaceholder}/>
    </label>
    <div className="people-grid">{shown.map(p => <ProfileCard profile={p} key={p.id} onOpen={() => onOpen(p)}/>)}</div>
    {!people.length && <section className="empty-state"><span>∿</span><h2>{t.discover.emptyTitle}</h2><p>{t.discover.emptyText}</p></section>}
    {hasMore && <button className="outline" disabled={busy} onClick={onMore}>{t.discover.more}</button>}
    </>}
  </>;
}
