/** Stable colour index (0–4) for a person's bubble, so the same person always looks the same. */
export function hueOf(key: string) {
  let hash = 0;
  for (let i = 0; i < key.length; i++) hash = (hash * 31 + key.charCodeAt(i)) >>> 0;
  return hash % 5;
}
export function initialOf(name?: string) {
  return (name || '').trim().slice(0, 1).toUpperCase() || '∿';
}
