import {LegalDraft} from "@/components/LegalDraft";

export const metadata = {title: "Terms of Service draft | Plotize"};

export default function Terms() {
  return <LegalDraft title="Terms of Service">
    <h2>Using Plotize</h2><p>Owner to review account eligibility, acceptable use, and rights in uploaded data and generated exports.</p>
    <h2>Subscriptions and cancellation</h2><p>Owner to confirm pricing, tax treatment, renewals, cancellation, refunds, and applicable withdrawal rights.</p>
    <h2>Support and service terms</h2><p>Owner to add the contracting entity, support details, and reviewed service terms.</p>
  </LegalDraft>;
}
