import {Suspense} from "react";
import {MarketingFAQ, MarketingFooter, PlanComparison, publicMetadata} from "@/components/Marketing";

export const metadata = publicMetadata("/pricing", "Pricing", "Compare Free and Pro Plotize plans.");

export default function Pricing() {
  return <div className="marketing">
    <section id="plan-comparison" className="marketing-shell marketing-band pricing-page">
      <p className="eyebrow">Plotize plans</p><h1>Free and Pro</h1>
      <p className="commercial-lede">Create your first charts for free. Upgrade for higher limits and unwatermarked video.</p>
      <Suspense fallback={<p role="status">Loading plans...</p>}><PlanComparison /></Suspense>
    </section>
    <MarketingFAQ />
    <MarketingFooter />
  </div>;
}
