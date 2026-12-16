const SOURCE_LABELS = { ai: "AI scope", edit: "Edited", restore: "Restored" };

// "2026-12-16T12:04:00Z" -> "16 Dec, 17:34" in the user's own time zone.
function formatTime(isoText) {
  return new Date(isoText).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// ---------------------------------------------------------------------------
// ScopeHistory — every saved version of this scope, newest first.
// When: after an edit you want to compare against, or go back to, the AI's
// original (or any earlier) version.
// How it works:
//   - Each row shows the version number, where it came from, hours, timeline
//     and when it was saved. The newest one is marked "Current".
//   - Restore asks the server to copy that version into a NEW version, so
//     nothing in the history is ever overwritten or lost.
// ---------------------------------------------------------------------------
export default function ScopeHistory({ versions, onRestore, busy }) {
  if (versions.length === 0) return null;

  return (
    <details className="history">
      <summary className="mono">
        History · {versions.length} {versions.length === 1 ? "version" : "versions"}
      </summary>
      <ol className="history-list">
        {versions.map((item) => (
          <li key={item.version} className="history-item">
            <span className="history-version mono">v{item.version}</span>
            <span className="history-meta">
              <strong>{item.note || SOURCE_LABELS[item.source] || item.source}</strong>
              <span className="muted small">
                {item.total_effort_hrs} hrs · {item.estimated_timeline} · {item.feature_count} features ·{" "}
                {formatTime(item.created_at)}
              </span>
            </span>
            {item.is_current ? (
              <span className="chip">Current</span>
            ) : (
              <button
                type="button"
                className="button button-ghost"
                onClick={() => onRestore(item.version)}
                disabled={busy}
                aria-label={`Restore version ${item.version}`}
              >
                Restore
              </button>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}
