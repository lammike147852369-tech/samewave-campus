import {useState} from 'react';
import type {AppCtx} from '../../lib/app';
import {useI18n} from '../../i18n';
import {PostFeed} from './PostFeed';
import {LiveRoom} from './LiveRoom';

/** Campus Square: public posts, and one live room for the whole campus. */
export function SquareView({ctx, onProfile}: {ctx: AppCtx; onProfile: (id: string) => void}) {
  const {t} = useI18n();
  const [tab, setTab] = useState<'posts' | 'room'>('posts');
  return <>
    <div className="page-heading">
      <div>
        <h1>{t.square.title}</h1>
        <p className="subtitle">{t.square.subtitle}</p>
      </div>
      <div className="segmented" role="tablist" aria-label={t.square.title}>
        {(['posts', 'room'] as const).map(key => <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'active' : ''} onClick={() => setTab(key)}>{t.square.tabs[key]}</button>)}
      </div>
    </div>
    {tab === 'posts' ? <PostFeed ctx={ctx} onProfile={onProfile}/> : <LiveRoom ctx={ctx} onProfile={onProfile}/>}
  </>;
}
export function stamp(seconds: number) {
  return new Date(seconds * 1000).toLocaleString([], {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'});
}
