"use client";

import {useEffect} from "react";
import {useRouter} from "next/navigation";
import {flushPendingTextUpdates} from "@/lib/useDebouncedTextUpdates";

/** Await draft commits before Next.js unmounts editors during link navigation. */
export function PendingTextNavigation() {
  const router = useRouter();
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      const anchor = (event.target as Element).closest?.("a[href]") as HTMLAnchorElement | null;
      if (!anchor || anchor.target || anchor.hasAttribute("download") || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const url = new URL(anchor.href);
      if (url.origin !== location.origin) return;
      const samePage = url.pathname === location.pathname && url.search === location.search;
      if (samePage && url.hash === location.hash) return;
      event.preventDefault();
      event.stopPropagation();
      void flushPendingTextUpdates().then((saved) => {
        if (!saved) return;
        if (samePage) {
          if (url.hash === "#main-content") {
            // A keyboard skip must not replace a workflow-defining fragment.
            const main = document.getElementById("main-content");
            main?.scrollIntoView({block: "start"});
            main?.focus({preventScroll: true});
            return;
          }
          // Next tracks history changes, but not a native fragment assignment.
          // Keep its canonical URL in sync before a queued save refreshes it.
          const oldURL = location.href;
          window.history.pushState(null, "", url.pathname + url.search + url.hash);
          window.dispatchEvent(new HashChangeEvent("hashchange", {oldURL, newURL: location.href}));
          requestAnimationFrame(() => {
            if (url.hash) {
              const target = document.getElementById(decodeURIComponent(url.hash.slice(1)));
              target?.scrollIntoView({block: "start"});
              target?.focus({preventScroll: true});
            } else window.scrollTo(0, 0);
          });
        } else router.push(url.pathname + url.search + url.hash);
      });
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, [router]);
  return null;
}
