import type {Me} from './api';

/**
 * Sign in first, wait for the owner's approval, then fill in the profile (owner-confirmed 2026-12-10).
 * The server decides every rule again; this only chooses which page to show.
 */
export function isApproved(me: Me, nowSeconds = Date.now() / 1000): boolean {
  const {status, expires} = me.verification;
  return status === 'approved' && expires !== null && expires > nowSeconds;
}

/** Why a signed-in student is still waiting: the request is with the owner, was not accepted, or has run out. */
export function waitingReason(me: Me, nowSeconds = Date.now() / 1000): 'pending' | 'rejected' | 'expired' | 'ask' {
  const {status} = me.verification;
  if (status === 'pending') return 'pending';
  if (status === 'rejected') return 'rejected';
  if (status === 'approved' && !isApproved(me, nowSeconds)) return 'expired';
  return 'ask';  // never asked (an account from before 2026-12-10 that has not signed in again)
}
