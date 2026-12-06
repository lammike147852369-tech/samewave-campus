import type {Dispatch, SetStateAction} from 'react';
import type {CampusApi, Config, Me} from './api';

/** Shared session tools that the page hands to every feature. */
export type AppCtx = {
  api: CampusApi;
  busy: boolean;
  config: Config | null;
  me: Me | null;
  /** Runs one server action at a time and shows any error. */
  run: (task: () => Promise<void>) => Promise<void>;
  notify: (text: string, isError?: boolean) => void;
  /** Accepts a fresh /me response as the current account. */
  adopt: (me: Me) => void;
  setMe: Dispatch<SetStateAction<Me | null>>;
};
