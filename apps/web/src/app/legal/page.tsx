import {LegalDraft} from "@/components/LegalDraft";

export const metadata = {title: "Legal Notice draft | Plotize"};

export default function LegalNotice() {
  return <LegalDraft title="Legal Notice / Impressum">
    <h2>Provider</h2><p>Owner to add the legal name, entity type, business address, and representative as applicable.</p>
    <h2>Contact and registration</h2><p>Owner to add direct contact information, applicable register details, VAT ID, and any other required disclosures.</p>
  </LegalDraft>;
}
