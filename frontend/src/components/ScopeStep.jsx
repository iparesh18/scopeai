import { useState } from "react";
import BulletList from "./BulletList.jsx";
import ScopeEditor from "./ScopeEditor.jsx";
import ScopeHistory from "./ScopeHistory.jsx";
import Segmented from "./Segmented.jsx";

const VIEWS = [
  { value: "high", label: "High-level" },
  { value: "detailed", label: "Detailed" },
];

function Chips({ items }) {
  return (
    <div className="chips">
      {items.map((item, index) => (
        <span className="chip" key={`${index}-${item}`}>
          {item}
        </span>
      ))}
    </div>
  );
}

// Past-project names are private, so they're never shown (the API still returns them).
function HighLevelView({ scope }) {
  const high = scope.high_level;
  return (
    <div className="scope-view">
      <BulletList title="What the client needs" items={high.summary_needs} />
      <BulletList title="What we deliver" items={high.deliverables} />
      <section className="scope-section">
        <h3>Core stack</h3>
        <Chips items={high.core_stack} />
      </section>
    </div>
  );
}

function DetailedView({ scope }) {
  const detailed = scope.detailed;
  return (
    <div className="scope-view">
      <BulletList title="Goals & users" items={detailed.goals_and_users} />
      <BulletList title="Constraints" items={detailed.constraints} />

      <section className="scope-section">
        <h3>Features in scope</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Feature</th>
                <th scope="col" className="num">Frontend</th>
                <th scope="col" className="num">Backend</th>
                <th scope="col" className="num">AI / integration</th>
                <th scope="col" className="num">Total hrs</th>
              </tr>
            </thead>
            <tbody>
              {detailed.features_in_scope.map((feature, index) => (
                <tr key={`${index}-${feature.feature_name}`}>
                  <td>
                    <strong>{feature.feature_name}</strong>
                    <div className="muted small">{feature.description}</div>
                  </td>
                  <td className="num">{feature.frontend_hrs}</td>
                  <td className="num">{feature.backend_hrs}</td>
                  <td className="num">{feature.ai_or_integration_hrs}</td>
                  <td className="num"><strong>{feature.total_hrs}</strong></td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan={4}>Total effort</td>
                <td className="num"><strong>{scope.high_level.total_effort_hrs}</strong></td>
              </tr>
            </tfoot>
          </table>
        </div>
      </section>

      <BulletList title="Out of scope" items={detailed.features_out_of_scope} />

      <section className="scope-section">
        <h3>Tech stack</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Layer</th>
                <th scope="col">Technology</th>
                <th scope="col">Why</th>
              </tr>
            </thead>
            <tbody>
              {detailed.tech_stack.map((layer, index) => (
                <tr key={`${index}-${layer.layer}`}>
                  <td className="muted">{layer.layer}</td>
                  <td><strong>{layer.technology}</strong></td>
                  <td className="muted">{layer.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <BulletList title="Timeline" items={detailed.timeline_breakdown} />
      <BulletList title="Risks & assumptions" items={detailed.risks_and_assumptions} />
    </div>
  );
}

// Step 3: the project scope, with a High-level / Detailed toggle.
// "Edit scope" swaps the read-only view for the editor; saving creates a new
// version (see the History list) and clears any documents made from the old scope.
export default function ScopeStep({ scope, versions, onCreateDocuments, onSaveScope, onRestore, busy }) {
  const [view, setView] = useState("high");
  const [editing, setEditing] = useState(false);

  // Close the editor only if the save worked; on an error the user keeps their changes.
  async function handleSave(draft) {
    const saved = await onSaveScope(draft);
    if (saved) setEditing(false);
  }

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <p className="eyebrow mono">Step 03</p>
          <h2>{editing ? "Edit scope" : "Project scope"}</h2>
        </div>
        {!editing && <Segmented label="Scope detail level" options={VIEWS} value={view} onChange={setView} />}
      </div>

      <div className="stats">
        <div className="stat">
          <span className="stat-value">{scope.high_level.total_effort_hrs}</span>
          <span className="stat-label mono">hours total</span>
        </div>
        <div className="stat">
          <span className="stat-value">{scope.high_level.estimated_timeline}</span>
          <span className="stat-label mono">timeline</span>
        </div>
        <div className="stat">
          <span className="stat-value">{scope.detailed.features_in_scope.length}</span>
          <span className="stat-label mono">features in scope</span>
        </div>
      </div>

      {editing ? (
        <ScopeEditor scope={scope} onSave={handleSave} onCancel={() => setEditing(false)} busy={busy} />
      ) : (
        <>
          <ScopeHistory versions={versions} onRestore={onRestore} busy={busy} />

          {/* key={view} replays the soft fade when switching views */}
          <div key={view} className="view-swap">
            {view === "high" ? <HighLevelView scope={scope} /> : <DetailedView scope={scope} />}
          </div>

          <div className="actions">
            <button type="button" className="button button-secondary" onClick={() => setEditing(true)} disabled={busy}>
              Edit scope
            </button>
            <button type="button" className="button button-primary" onClick={onCreateDocuments} disabled={busy}>
              Create documents
              <span className="button-arrow" aria-hidden="true">→</span>
            </button>
          </div>
        </>
      )}
    </div>
  );
}
