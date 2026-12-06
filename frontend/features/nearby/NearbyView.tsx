import {useEffect, useRef, useState} from 'react';
import {ApiError, type NearbyPerson, type NearbyResult} from '../../lib/api';
import type {AppCtx} from '../../lib/app';
import {useI18n} from '../../i18n';
import {ProfileCard} from '../../components/ProfileCard';

/** The server accepts one position every 5 minutes; wait a little longer so a timer tick is never refused. */
export const UPDATE_EVERY_MS = 5 * 60 * 1000 + 5000;

/** Asks the browser for one position fix. The exact position goes only to our own server, which shifts and rounds it. */
function locate(): Promise<GeolocationPosition> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {reject(new Error('unsupported')); return;}
    navigator.geolocation.getCurrentPosition(resolve, reject, {enableHighAccuracy: true, timeout: 12000, maximumAge: 60000});
  });
}

/**
 * Nearby classmates. Off until the student turns it on; shows rough bands only.
 * While it is on, the position is updated only while this tab is open and the page is visible,
 * at most every 5 minutes (never watchPosition, never in the background). Leaving the tab stops it.
 */
export function NearbyView({ctx, onProfile}: {ctx: AppCtx; onProfile: (person: NearbyPerson) => void}) {
  const {t} = useI18n();
  const {api, busy, run, notify} = ctx;
  const [data, setData] = useState<NearbyResult | null>(null);
  const enabled = !!data?.status.enabled;
  const sending = useRef(false);
  useEffect(() => {void run(async () => setData(await api.request<NearbyResult>('/nearby')));}, []); // eslint-disable-line react-hooks/exhaustive-deps

  const send = async () => {
    const position = await locate();
    return api.request<NearbyResult>('/nearby/presence', 'POST', {lat: position.coords.latitude, lng: position.coords.longitude, accuracy: position.coords.accuracy});
  };
  const share = () => run(async () => {
    let result: NearbyResult;
    try {result = await send();}
    catch (e) {
      if (e instanceof ApiError) throw e.status === 429 ? new Error(t.nearby.tooSoon) : e;
      const code = (e as GeolocationPositionError).code;
      throw new Error(e instanceof Error && e.message === 'unsupported' ? t.nearby.unsupported : code === 1 ? t.nearby.denied : t.nearby.failed);
    }
    setData(result);
    notify(result.outside_campus ? t.nearby.outside : t.nearby.on, !!result.outside_campus);
  });

  // Quiet automatic update while the tab is open: skipped when the page is hidden, stopped on leaving.
  useEffect(() => {
    if (!enabled) return undefined;
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible' || sending.current) return;
      sending.current = true;
      send().then(setData).catch(() => undefined).finally(() => {sending.current = false;});
    }, UPDATE_EVERY_MS);
    return () => window.clearInterval(timer);
  }, [enabled]); // eslint-disable-line react-hooks/exhaustive-deps

  const stop = () => run(async () => {setData(await api.request<NearbyResult>('/nearby/presence', 'DELETE', {})); notify(t.nearby.off);});
  const like = (person: NearbyPerson) => run(async () => {
    const result = person.liked ? await api.request<{matched: boolean}>('/likes/' + encodeURIComponent(person.id), 'DELETE', {})
      : await api.request<{matched: boolean}>('/likes', 'POST', {target_id: person.id});
    setData(d => d ? {...d, items: d.items.map(p => p.id === person.id ? {...p, liked: !person.liked} : p)} : d);
    notify(person.liked ? t.match.likeRemoved : result.matched ? t.match.matched(person.nickname || '') : t.match.likeSent);
  });
  const until = (seconds: number) => new Date(seconds * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});

  if (!data) return null;
  if (!data.status.enabled) return <section className="form-card nearby-intro" aria-label={t.nearby.title}>
    <h2>{t.nearby.title}</h2>
    <p>{t.nearby.intro}</p>
    <ul>{t.nearby.rules.map(rule => <li key={rule}>{rule}</li>)}</ul>
    <button className="primary" disabled={busy} onClick={() => void share()}>{t.nearby.turnOn}</button>
  </section>;
  return <section aria-label={t.nearby.title}>
    <div className="info-banner nearby-status">
      <span>{t.nearby.active(until(data.status.expires_at!))}</span>
      <span className="button-row">
        <button className="outline" disabled={busy} onClick={() => void stop()}>{t.nearby.turnOff}</button>
      </span>
    </div>
    <div className="people-grid">{data.items.map(p => <ProfileCard profile={p} key={p.id} onOpen={() => onProfile(p)} footer={<>
      <p className="match-reason"><strong>{t.nearby.range[p.distance]}</strong>{p.shared_interests.length > 0 && <><br/>{t.match.shared}{p.shared_interests.map(tag => <span key={tag} className="tag rare">{tag}</span>)}</>}</p>
      <button className={p.liked ? 'outline' : 'primary'} disabled={busy} aria-pressed={!!p.liked} onClick={() => void like(p)}>{p.liked ? t.match.liked : t.match.like}</button>
    </>}/>)}</div>
    {!data.items.length && <section className="empty-state"><span>⌖</span><h2>{t.nearby.emptyTitle}</h2><p>{t.nearby.emptyText}</p></section>}
  </section>;
}
