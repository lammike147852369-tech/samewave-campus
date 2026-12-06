import {expect, it} from 'vitest';
import {fillRings, RING_CAPACITY, ringPositions} from '../components/Orbit';
import {hueOf, initialOf} from '../lib/avatar';

it('stops adding people to a ring once it is full and leaves the rest to the list', () => {
  const rings = fillRings(Array(RING_CAPACITY[0] + 2).fill(0));
  expect(rings.filter(r => r === 0)).toHaveLength(RING_CAPACITY[0]);
  expect(rings.slice(-2)).toEqual([-1, -1]);
  expect(ringPositions(rings).slice(-2)).toEqual([null, null]);
});
it('keeps every position inside the square and spreads people on the same ring apart', () => {
  const positions = ringPositions(fillRings([0, 0, 1, 1, 1, 2, 2])) as {left: string; top: string}[];
  for (const p of positions) for (const v of [p.left, p.top]) {expect(parseFloat(v)).toBeGreaterThanOrEqual(0); expect(parseFloat(v)).toBeLessThanOrEqual(100);}
  expect(new Set(positions.map(p => p.left + p.top)).size).toBe(positions.length);
});
it('gives each person a stable colour and initial', () => {
  expect(hueOf('same-id')).toBe(hueOf('same-id'));
  expect([0, 1, 2, 3, 4]).toContain(hueOf('another-id'));
  expect([initialOf(' amir'), initialOf('小林'), initialOf('')]).toEqual(['A', '小', '∿']);
});
