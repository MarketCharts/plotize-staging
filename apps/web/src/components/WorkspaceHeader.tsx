import type {ReactNode} from "react";

import {InfoTooltip} from "@/components/InfoTooltip";

export function WorkspaceHeader({
  eyebrow,
  title,
  description,
  help,
  actions,
}: {
  eyebrow: string;
  title: string;
  description: string;
  help?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="workspace-header">
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
      </div>
      <div className="workspace-header-support">
        <p>{description}{help ? <InfoTooltip content={help} /> : null}</p>
        {actions ? <div className="workspace-header-actions">{actions}</div> : null}
      </div>
    </header>
  );
}
