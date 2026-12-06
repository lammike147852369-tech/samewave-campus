import {useState} from 'react';
import {Me, PrivateProfile, Profile, splitInterests} from '../../lib/api';

/** Unsaved profile edits. Kept at page level so switching tabs does not lose them. */
export function useProfileDraft() {
  const [profile, setProfile] = useState<Profile>({});
  const [privateData, setPrivate] = useState<PrivateProfile>({});
  const [interests, setInterests] = useState('');
  const currentProfile = {...profile, interests: splitInterests(interests)};
  return {
    profile, setProfile, privateData, setPrivate, interests, setInterests, currentProfile,
    load(me: Me) {setProfile(me.profile); setPrivate(me.private); setInterests((me.profile.interests || []).join('，'));},
    reset() {setProfile({}); setPrivate({}); setInterests('');},
    isDirty(me: Me | null) {
      return !!me && (JSON.stringify(currentProfile) !== JSON.stringify({...me.profile, interests: me.profile.interests || []})
        || JSON.stringify(privateData) !== JSON.stringify(me.private));
    },
  };
}
export type ProfileDraft = ReturnType<typeof useProfileDraft>;
