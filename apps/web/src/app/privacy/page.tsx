import {LegalDraft} from "@/components/LegalDraft";

export const metadata = {title: "Privacy Policy draft | Plotize"};

export default function Privacy() {
  return <LegalDraft title="Privacy Policy">
    <h2>Who is responsible</h2><p>Owner to add the controller, contact details, and privacy contact.</p>
    <h2>What is processed and why</h2><p>Owner to review account data, uploaded data, render outputs, optional AI processing, payments, and operational logs. Specify purposes, legal bases, recipients, and transfers.</p>
    <h2>Retention and your choices</h2><p>Owner to document retention, deletion and backup practices, rights requests, the relevant supervisory authority, and essential cookies.</p>
  </LegalDraft>;
}
