import { useState } from "react";

// Lists edited as plain text, one item per line. [field key, label, which half of the scope]
const HIGH_LISTS = [
  ["summary_needs", "What the client needs"],
  ["deliverables", "What we deliver"],
  ["core_stack", "Core stack"],
];
const DETAILED_LISTS = [
  ["goals_and_users", "Goals & users"],
  ["constraints", "Constraints"],
  ["features_out_of_scope", "Out of scope"],
  ["timeline_breakdown", "Timeline"],
  ["risks_and_assumptions", "Risks & assumptions"],
];
const HOUR_FIELDS = [
  ["frontend_hrs", "Frontend"],
  ["backend_hrs", "Backend"],
  ["ai_or_integration_hrs", "AI / integration"],
];

// Rows we add or remove need a stable React key that isn't their position.
let nextRowId = 1;
function withRowId(row) {
  nextRowId += 1;
  return { ...row, rowId: nextRowId };
}

// "12" -> 12, "" or "abc" -> 0. The server double-checks the range.
function toHours(value) {
  const hours = parseInt(value, 10);
  return Number.isNaN(hours) ? 0 : hours;
}

// Scope from the API -> editable form state (lists become multi-line text).
function scopeToForm(scope) {
  const lists = {};
  for (const [key] of HIGH_LISTS) lists[key] = scope.high_level[key].join("\n");
  for (const [key] of DETAILED_LISTS) lists[key] = scope.detailed[key].join("\n");
  return {
    timeline: scope.high_level.estimated_timeline,
    lists,
    features: scope.detailed.features_in_scope.map(withRowId),
    stack: scope.detailed.tech_stack.map(withRowId),
  };
}

// Form state -> the { high_level, detailed } body PUT /scope expects.
// Totals are sent as 0: the server always recalculates them.
function formToDraft(form) {
  const splitLines = (text) => text.split("\n").map((line) => line.trim()).filter(Boolean);
  const high = { estimated_timeline: form.timeline, total_effort_hrs: 0 };
  for (const [key] of HIGH_LISTS) high[key] = splitLines(form.lists[key]);
  const detailed = {
    features_in_scope: form.features.map((feature) => ({
      feature_name: feature.feature_name,
      description: feature.description,
      frontend_hrs: toHours(feature.frontend_hrs),
      backend_hrs: toHours(feature.backend_hrs),
      ai_or_integration_hrs: toHours(feature.ai_or_integration_hrs),
      total_hrs: 0,
    })),
    tech_stack: form.stack.map(({ layer, technology, reason }) => ({ layer, technology, reason })),
  };
  for (const [key] of DETAILED_LISTS) detailed[key] = splitLines(form.lists[key]);
  return { high_level: high, detailed };
}

// ---------------------------------------------------------------------------
// ScopeEditor — lets the user correct the AI's scope before documents are written.
// When: the AI got an estimate wrong, missed a feature, or the client changed
// their mind on a call. Saving is instant (no AI call) and creates a new version,
// so the AI's original can always be restored from the history.
// How it works:
//   1. Copies the scope into local form state (lists as one-item-per-line text).
//   2. Every change updates only that form state; the real scope is untouched
//      until Save, so Cancel simply throws the copy away.
//   3. The total updates live as hours change, but the server recalculates it
//      on save anyway, so the numbers can never disagree.
//   4. Save sends { high_level, detailed } to onSave (App -> PUT /scope).
// ---------------------------------------------------------------------------
export default function ScopeEditor({ scope, onSave, onCancel, busy }) {
  const [form, setForm] = useState(() => scopeToForm(scope)); // The function runs once, on first render

  const liveTotal = form.features.reduce(
    (sum, feature) =>
      sum + toHours(feature.frontend_hrs) + toHours(feature.backend_hrs) + toHours(feature.ai_or_integration_hrs),
    0
  );

  function updateList(key, text) {
    setForm((current) => ({ ...current, lists: { ...current.lists, [key]: text } }));
  }

  // Shared by the feature rows and the stack rows: change one field of one row.
  function updateRow(group, rowId, field, value) {
    setForm((current) => ({
      ...current,
      [group]: current[group].map((row) => (row.rowId === rowId ? { ...row, [field]: value } : row)),
    }));
  }

  function removeRow(group, rowId) {
    setForm((current) => ({ ...current, [group]: current[group].filter((row) => row.rowId !== rowId) }));
  }

  function addRow(group, emptyRow) {
    setForm((current) => ({ ...current, [group]: [...current[group], withRowId(emptyRow)] }));
  }

  function handleSubmit(event) {
    event.preventDefault();
    onSave(formToDraft(form));
  }

  return (
    <form className="scope-editor" onSubmit={handleSubmit} aria-label="Edit scope">
      <section className="scope-section">
        <h3>Features in scope</h3>
        <div className="editor-rows">
          {form.features.map((feature, index) => (
            <div className="editor-row" key={feature.rowId}>
              <div className="editor-row-main">
                <input
                  aria-label={`Feature ${index + 1} name`}
                  value={feature.feature_name}
                  onChange={(event) => updateRow("features", feature.rowId, "feature_name", event.target.value)}
                  placeholder="Feature name"
                  required
                />
                <input
                  aria-label={`Feature ${index + 1} description`}
                  value={feature.description}
                  onChange={(event) => updateRow("features", feature.rowId, "description", event.target.value)}
                  placeholder="What it does for the user"
                />
              </div>
              <div className="editor-hours">
                {HOUR_FIELDS.map(([field, label]) => (
                  <label key={field} className="hours-field">
                    <span className="mono">{label}</span>
                    <input
                      type="number"
                      min="0"
                      step="1"
                      inputMode="numeric"
                      aria-label={`Feature ${index + 1} ${label} hours`}
                      value={feature[field]}
                      onChange={(event) => updateRow("features", feature.rowId, field, event.target.value)}
                    />
                  </label>
                ))}
                <button
                  type="button"
                  className="link-button"
                  onClick={() => removeRow("features", feature.rowId)}
                  disabled={form.features.length === 1}
                  aria-label={`Remove feature ${index + 1}`}
                >
                  Remove
                </button>
              </div>
            </div>
          ))}
        </div>
        <button
          type="button"
          className="link-button"
          onClick={() =>
            addRow("features", { feature_name: "", description: "", frontend_hrs: 0, backend_hrs: 0, ai_or_integration_hrs: 0, total_hrs: 0 })
          }
        >
          + Add feature
        </button>
      </section>

      <section className="scope-section">
        <h3>Tech stack</h3>
        <div className="editor-rows">
          {form.stack.map((layer, index) => (
            <div className="editor-row editor-row-stack" key={layer.rowId}>
              <input
                aria-label={`Stack layer ${index + 1}`}
                value={layer.layer}
                onChange={(event) => updateRow("stack", layer.rowId, "layer", event.target.value)}
                placeholder="Layer"
              />
              <input
                aria-label={`Stack layer ${index + 1} technology`}
                value={layer.technology}
                onChange={(event) => updateRow("stack", layer.rowId, "technology", event.target.value)}
                placeholder="Technology"
              />
              <input
                aria-label={`Stack layer ${index + 1} reason`}
                value={layer.reason}
                onChange={(event) => updateRow("stack", layer.rowId, "reason", event.target.value)}
                placeholder="Why"
              />
              <button
                type="button"
                className="link-button"
                onClick={() => removeRow("stack", layer.rowId)}
                aria-label={`Remove stack layer ${index + 1}`}
              >
                Remove
              </button>
            </div>
          ))}
        </div>
        <button type="button" className="link-button" onClick={() => addRow("stack", { layer: "", technology: "", reason: "" })}>
          + Add layer
        </button>
      </section>

      <section className="scope-section">
        <div className="field">
          <label htmlFor="edit-timeline">Overall timeline</label>
          <input
            id="edit-timeline"
            value={form.timeline}
            onChange={(event) => setForm((current) => ({ ...current, timeline: event.target.value }))}
            required
          />
          <p className="muted small">Not recalculated for you. Update it if the hours changed a lot.</p>
        </div>
      </section>

      <div className="editor-lists">
        {[...HIGH_LISTS, ...DETAILED_LISTS].map(([key, label]) => (
          <div className="field" key={key}>
            <label htmlFor={`edit-${key}`}>{label}</label>
            <textarea
              id={`edit-${key}`}
              rows={3}
              value={form.lists[key]}
              onChange={(event) => updateList(key, event.target.value)}
              placeholder="One item per line"
            />
          </div>
        ))}
      </div>

      <div className="actions">
        <span className="hint muted small" aria-live="polite">
          New total: <strong>{liveTotal} hrs</strong>
        </span>
        <button type="button" className="button button-secondary" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
        <button type="submit" className="button button-primary" disabled={busy}>
          Save changes
          <span className="button-arrow" aria-hidden="true">→</span>
        </button>
      </div>
    </form>
  );
}
