import type {ReactNode} from "react";
import {MarketingFooter} from "@/components/Marketing";

export function LegalDraft({title, children}: {title: string; children: ReactNode}) {
  return <div className="marketing">
    <article className="marketing-shell marketing-band">
      <p className="eyebrow">Plotize legal</p><h1>{title}</h1>
      <p className="legal-note"><strong>Draft for owner review.</strong> This page is incomplete and is not a finalized policy.</p>
      {children}
    </article>
    <MarketingFooter />
  </div>;
}
