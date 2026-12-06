'use client';
import {createContext, useContext, useEffect, useState} from 'react';
import {zh, type Dict} from './zh';
import {en} from './en';

export type Lang = 'zh' | 'en';
const dictionaries: Record<Lang, Dict> = {zh, en};
const STORAGE_KEY = 'samewave-lang';
/** Star signs are stored in Chinese (the original data format) and translated only for display. */
export const SIGN_VALUES = zh.signs;
export function signLabel(value: string | undefined, t: Dict) {
  const index = value ? SIGN_VALUES.indexOf(value) : -1;
  return index >= 0 ? t.signs[index] : value || '';
}

type I18n = {lang: Lang; t: Dict; setLang: (lang: Lang) => void};
const I18nContext = createContext<I18n>({lang: 'zh', t: zh, setLang: () => {}});

export function I18nProvider({children}: {children: React.ReactNode}) {
  const [lang, setLangState] = useState<Lang>('zh');
  useEffect(() => {
    try {const saved = localStorage.getItem(STORAGE_KEY); if (saved === 'zh' || saved === 'en') setLangState(saved);} catch {/* storage blocked: keep default */}
  }, []);
  useEffect(() => {document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';}, [lang]);
  const setLang = (next: Lang) => {
    setLangState(next);
    // Only the language choice is stored; no account data is kept in the browser.
    try {localStorage.setItem(STORAGE_KEY, next);} catch {/* ignore */}
  };
  return <I18nContext.Provider value={{lang, t: dictionaries[lang], setLang}}>{children}</I18nContext.Provider>;
}
export const useI18n = () => useContext(I18nContext);
