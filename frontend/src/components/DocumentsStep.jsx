import { useState } from "react";
import { documentDownloadUrl } from "../api.js";
import BulletList from "./BulletList.jsx";
import Segmented from "./Segmented.jsx";

const DOC_TYPES = [
  { value: "client", label: "Client document" },
  { value: "internal", label: "Internal spec" },
];

function ClientPreview({ doc }) {
  return (
    <article className="doc-preview">
      <p className="eyebrow mono">Proposal</p>
      <h2>{doc.project_title}</h2>
      <p className="doc-lede">{doc.overview}</p>
      <BulletList title="What we understand you need" items={doc.what_we_understand_you_need} />
      <BulletList title="What we will build" items={doc.what_we_will_build} />
      <BulletList title="What is not included" items={doc.what_is_not_included} />
      <section className="scope-section">
        <h3>Estimated effort &amp; timeline</h3>
        <p>
          About {doc.estimated_hours} hours of work, delivered over {doc.estimated_timeline}.
        </p>
      </section>
      <BulletList title="Next steps for approval" items={doc.next_steps_for_approval} />
    </article>
  );
}

function InternalPreview({ spec }) {
  return (
    <article className="doc-preview">
      <p className="eyebrow mono">Internal spec</p>
      <h2>{spec.project_title}</h2>
      <p className="doc-lede">{spec.executive_summary}</p>
      <BulletList title="Goals & users" items={spec.goals_and_users} />
      <section className="scope-section">
        <h3>Features in scope ({spec.total_effort_hrs} hrs)</h3>
        <ul>
          {spec.features_in_scope.map((feature, index) => (
            <li key={`${index}-${feature.feature_name}`}>
              <strong>{feature.feature_name}</strong> — {feature.total_hrs} hrs (FE {feature.frontend_hrs} / BE{" "}
              {feature.backend_hrs} / AI {feature.ai_or_integration_hrs})
            </li>
          ))}
        </ul>
      </section>
      <BulletList title="Out of scope" items={spec.features_out_of_scope} />
      <section className="scope-section">
        <h3>Tech stack</h3>
        <ul>
          {spec.tech_stack.map((layer, index) => (
            <li key={`${index}-${layer.layer}`}>
              <strong>{layer.layer}:</strong> {layer.technology} — {layer.reason}
            </li>
          ))}
        </ul>
      </section>
      <BulletList title="Timeline" items={spec.timeline_breakdown} />
      <BulletList title="Risks & assumptions" items={spec.risks_and_assumptions} />
    </article>
  );
}

// Step 4: preview both documents and download them as Markdown or PDF.
// "Regenerate" asks the AI for a fresh draft of both, from the current scope.
export default function DocumentsStep({ briefId, documents, onRegenerate, busy }) {
  const [docType, setDocType] = useState("client");

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <p className="eyebrow mono">Step 04</p>
          <h2>Documents</h2>
        </div>
        <Segmented label="Document type" options={DOC_TYPES} value={docType} onChange={setDocType} />
      </div>

      <div className="download-row">
        <span className="muted small">
          {docType === "client" ? "Plain English, ready for the client to sign off." : "The technical version, for your dev team."}
        </span>
        <div className="download-buttons">
          <button type="button" className="button button-ghost" onClick={onRegenerate} disabled={busy}>
            Regenerate
          </button>
          <a className="button button-secondary" href={documentDownloadUrl(briefId, docType, "md")}>
            Download .md
          </a>
          <a className="button button-secondary" href={documentDownloadUrl(briefId, docType, "pdf")}>
            Download .pdf
          </a>
        </div>
      </div>

      {/* key={docType} replays the soft fade when switching documents */}
      <div key={docType} className="view-swap">
        {docType === "client" ? (
          <ClientPreview doc={documents.client_document} />
        ) : (
          <InternalPreview spec={documents.internal_spec} />
        )}
      </div>
    </div>
  );
}
