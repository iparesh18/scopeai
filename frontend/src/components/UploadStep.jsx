import { useState } from "react";
import Segmented from "./Segmented.jsx";

const SAMPLE_BRIEF = `Call notes — Bloom & Brew Café (owner: Maria)

Maria runs a busy café with 2 locations. Right now people order at the counter and the queue goes out the door at 8am.
She wants customers to order coffee and pastries online and pick them up without waiting.
Customers must be able to pay by card when they order (she already uses Stripe for her catering invoices).
Staff need a simple screen behind the counter that shows new orders as they come in, so they can mark them ready.
Customers should get a text or email when their order is ready.
Nice to have later: a loyalty stamp card (buy 9, get the 10th free).
Budget is around $12,000. She wants it live before the spring menu launch at the start of April.`;

const INPUT_MODES = [
  { value: "text", label: "Paste text" },
  { value: "pdf", label: "Upload PDF" },
];

const MAX_PDF_MB = 10; // Same limit as the backend

// Step 1: paste call notes / an email, or upload a PDF brief.
export default function UploadStep({ onAnalyse, busy }) {
  const [mode, setMode] = useState("text");
  const [text, setText] = useState("");
  const [file, setFile] = useState(null);
  const [fileError, setFileError] = useState(null);

  function handleFileChange(event) {
    const chosen = event.target.files[0] || null;
    if (chosen && chosen.size > MAX_PDF_MB * 1024 * 1024) {
      setFile(null);
      setFileError(`That PDF is over ${MAX_PDF_MB} MB. Try a smaller file.`);
      return;
    }
    setFile(chosen);
    setFileError(null);
  }

  const canSubmit = mode === "text" ? text.trim().length > 0 : file !== null;

  function handleSubmit(event) {
    event.preventDefault();
    if (mode === "text") onAnalyse({ text });
    else onAnalyse({ file });
  }

  return (
    <form className="card" onSubmit={handleSubmit}>
      <div className="card-header">
        <div>
          <p className="eyebrow mono">Step 01</p>
          <h2>Start with the client's brief</h2>
        </div>
        <Segmented label="Brief input type" options={INPUT_MODES} value={mode} onChange={setMode} />
      </div>

      {mode === "text" ? (
        <div className="field">
          <div className="field-row">
            <label htmlFor="brief-text">Brief text</label>
            <button type="button" className="link-button" onClick={() => setText(SAMPLE_BRIEF)}>
              Use a sample brief
            </button>
          </div>
          <textarea
            id="brief-text"
            rows={11}
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="Paste call notes, an email thread or a brief. Messy is fine."
          />
        </div>
      ) : (
        <div className="field">
          <label htmlFor="brief-file">PDF brief</label>
          <div className={file ? "dropzone has-file" : "dropzone"}>
            <input
              id="brief-file"
              type="file"
              accept="application/pdf,.pdf"
              onChange={handleFileChange}
            />
            <span className="dropzone-title">{file ? "Ready to analyse" : "Drop a PDF here, or click to choose"}</span>
            <span className="muted small">
              {file ? `Selected: ${file.name}` : `Up to ${MAX_PDF_MB} MB. Scanned images won't work; it needs real text.`}
            </span>
          </div>
          {fileError && (
            <p className="field-error small" role="alert">
              {fileError}
            </p>
          )}
        </div>
      )}

      <div className="actions">
        <span className="muted small hint">Nothing is shared with the client until you send the documents.</span>
        <button type="submit" className="button button-primary" disabled={!canSubmit || busy}>
          Analyse brief
          <span className="button-arrow" aria-hidden="true">→</span>
        </button>
      </div>
    </form>
  );
}
