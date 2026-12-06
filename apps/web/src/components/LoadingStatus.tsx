type LoadingStatusProps = {
  label: string;
  detail?: string | null;
  compact?: boolean;
};

export function LoadingStatus({label, detail, compact = false}: LoadingStatusProps) {
  return (
    <div
      aria-busy="true"
      aria-live="polite"
      className={`loading-status${compact ? " compact" : ""}`}
      role="status"
    >
      <span aria-hidden="true" className="loading-spinner" />
      <span><strong>{label}</strong>{detail && detail !== label ? <small>{detail}</small> : null}</span>
    </div>
  );
}
