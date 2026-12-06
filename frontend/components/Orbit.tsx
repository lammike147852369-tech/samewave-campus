/** Places items evenly on three rings around a centre. Ring 0 is closest. Sizes are % of the square. */
const RADIUS = [20, 33, 45];
export const RING_CAPACITY = [4, 6, 7];

export function ringPositions(ringOf: number[]) {
  const counts = [0, 0, 0], totals = [0, 0, 0];
  ringOf.forEach(ring => {if (ring >= 0) totals[ring]++;});
  return ringOf.map(ring => {
    if (ring < 0) return null;
    const angle = (-90 + ring * 37 + (360 / totals[ring]) * counts[ring]++) * Math.PI / 180;
    return {left: 50 + RADIUS[ring] * Math.cos(angle) + '%', top: 50 + RADIUS[ring] * Math.sin(angle) + '%'};
  });
}
/** Assigns each wanted ring, skipping items once a ring is full (-1 = not shown). */
export function fillRings(wanted: number[]) {
  const used = [0, 0, 0];
  return wanted.map(ring => used[ring] < RING_CAPACITY[ring] ? (used[ring]++, ring) : -1);
}
export function OrbitFrame({centre, children, label}: {centre: React.ReactNode; children: React.ReactNode; label?: string}) {
  return <div className="orbit" role={label ? 'group' : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
    <span className="orbit-ring r3"/><span className="orbit-ring r2"/><span className="orbit-ring r1"/>
    <span className="orbit-pulse"/><span className="orbit-pulse late"/>
    <span className="orbit-me">{centre}</span>
    {children}
  </div>;
}
