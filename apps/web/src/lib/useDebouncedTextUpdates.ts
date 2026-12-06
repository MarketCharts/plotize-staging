"use client";

import {useEffect, useRef, useState} from "react";

export const TEXT_SAVE_DELAY_MS = 3000;
const pendingEditors = new Set<() => Promise<boolean>>();

export async function flushPendingTextUpdates(): Promise<boolean> {
  // Saving may refresh/remount an editor and replace its registration. Iterate
  // the navigation's original editors, not a live Set that can revisit them.
  for (const flush of [...pendingEditors]) {
    if (!await flush()) return false;
  }
  return true;
}

/** Persist recoverable drafts immediately; serialize commits after an idle period. */
export function useDebouncedTextUpdates(
  key: string,
  save: (updates: Record<string, string>) => Promise<boolean>,
) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const changes = useRef<Record<string, string>>({});
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saving = useRef<Promise<boolean> | null>(null);
  const saveRef = useRef(save);
  saveRef.current = save;
  const storageKey = `datareel:text-drafts:${key}`;
  const persist = () => {
    if (Object.keys(changes.current).length) localStorage.setItem(storageKey, JSON.stringify(changes.current));
    else localStorage.removeItem(storageKey);
  };
  const flush = async (drain = true): Promise<boolean> => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
    if (saving.current) {
      if (!await saving.current) return false;
      return flush(drain);
    }
    if (!Object.keys(changes.current).length) return true;
    const snapshot = {...changes.current};
    const request = Promise.resolve().then(async () => {
      if (!await saveRef.current(snapshot)) return false;
      for (const [name, value] of Object.entries(snapshot)) {
        if (changes.current[name] === value) delete changes.current[name];
      }
      setDrafts((current) => Object.fromEntries(Object.entries(current).filter(([name, value]) => snapshot[name] !== value || changes.current[name] !== undefined)));
      persist();
      return true;
    }).catch(() => false).finally(() => {
      if (saving.current === request) saving.current = null;
    });
    saving.current = request;
    if (!await request) return false;
    return drain && Object.keys(changes.current).length ? flush() : true;
  };
  const flushRef = useRef(flush);
  flushRef.current = flush;
  useEffect(() => {
    const stored = localStorage.getItem(storageKey);
    if (stored) {
      try {
        const recovered: unknown = JSON.parse(stored);
        if (recovered && typeof recovered === "object" && !Array.isArray(recovered)) {
          changes.current = Object.fromEntries(Object.entries(recovered).filter(([, value]) => typeof value === "string"));
          setDrafts({...changes.current});
          timer.current = setTimeout(() => { void flushRef.current(false); }, TEXT_SAVE_DELAY_MS);
        }
      } catch { localStorage.removeItem(storageKey); }
    }
    const commit = () => flushRef.current();
    const onPageHide = () => { void commit(); };
    pendingEditors.add(commit);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      if (timer.current !== null) clearTimeout(timer.current);
      void commit();
      pendingEditors.delete(commit);
      window.removeEventListener("pagehide", onPageHide);
    };
  }, [storageKey]);
  const update = (name: string, value: string) => {
    changes.current[name] = value;
    setDrafts((current) => ({...current, [name]: value}));
    persist();
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = setTimeout(() => { void flushRef.current(false); }, TEXT_SAVE_DELAY_MS);
  };
  return {drafts, update, flush: () => flushRef.current()};
}
