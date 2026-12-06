"use client";

import {useEffect, useState} from "react";
import {apiClient} from "./client";
import type {components} from "./schema";

export type AccountUsage = components["schemas"]["AccountUsage"];

export function useAccountUsage(refresh?: string | number) {
  const [hosted, setHosted] = useState<boolean>();
  const [usage, setUsage] = useState<AccountUsage>();
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const hosted = document.documentElement.dataset.runtime === "hosted";
    setHosted(hosted);
    if (!hosted) {setLoading(false); return;}
    const controller = new AbortController();
    setLoading(true);
    void apiClient.GET("/v1/me/usage", {signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10_000)])}).then(({data, response}) => {
      if (controller.signal.aborted) return;
      if (data) setUsage(data);
      setFailed(!data && response.status !== 404);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    }).finally(() => {if (!controller.signal.aborted) setLoading(false);});
    return () => controller.abort();
  }, [refresh]);
  return {usage, failed, loading, hosted};
}
