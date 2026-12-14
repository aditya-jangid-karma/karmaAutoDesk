const LABELS = { queued: 'Queued', running: 'Running', done: 'Done', failed: 'Failed', cancelled: 'Cancelled' };

/** Ledger-style marks: a tick for done, a cross for failed, an open ring while waiting. */
export default function StatusMark({ status, showLabel = false }) {
  const label = LABELS[status] || status;
  return (
    <span className={`mark mark-${status}`} title={label}>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
        {status === 'queued' && <circle cx="8" cy="8" r="5" fill="none" stroke="currentColor" strokeWidth="1.6" />}
        {status === 'running' && <circle className="pulse" cx="8" cy="8" r="5" fill="currentColor" />}
        {status === 'done' && (
          <path
            d="M2.5 8.5l3.7 3.7L13.5 4"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        )}
        {status === 'failed' && (
          <path
            d="M3.5 3.5l9 9M12.5 3.5l-9 9"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
          />
        )}
        {status === 'cancelled' && (
          <path d="M3 8h10" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        )}
      </svg>
      {showLabel ? <span className="mark-label">{label}</span> : <span className="sr-only">{label}</span>}
    </span>
  );
}
