import { useEffect, useRef, useState } from "react";
import {
  createBrief,
  createDocuments,
  createPlan,
  extractNeeds,
  getQuestions,
  listScopeVersions,
  restoreScopeVersion,
  saveAnswers,
  updateScope,
} from "./api.js";
import Stepper from "./components/Stepper.jsx";
import UploadStep from "./components/UploadStep.jsx";
import QuestionsStep from "./components/QuestionsStep.jsx";
import ScopeStep from "./components/ScopeStep.jsx";
import DocumentsStep from "./components/DocumentsStep.jsx";
import BusyBanner from "./components/BusyBanner.jsx";

const STEPS = ["Upload brief", "Questions", "Scope", "Documents"];

// What the loading panel shows while each task runs.
// live: true -> the server streams real progress; each stage `id` matches the
// `stage` the backend sends (see plan_steps / document_steps), so the bars
// light up as each step really starts. Otherwise the stages advance on a timer.
const TASKS = {
  analyse: {
    title: "Reading the brief",
    stages: [
      { id: "read", label: "Working out what the client actually needs…" },
      { id: "extract", label: "Pulling out goals, users and must-haves…" },
      { id: "gaps", label: "Spotting what the brief leaves out…" },
    ],
  },
  scope: {
    title: "Building the scope",
    live: true,
    stages: [
      { id: "search", label: "Finding similar past projects…" },
      { id: "research", label: "Researching the stack and hours…" },
      { id: "write", label: "Writing the high-level and detailed scope…" },
      { id: "save", label: "Checking the hours and saving…" },
    ],
  },
  documents: {
    title: "Writing the documents",
    live: true,
    stages: [
      { id: "internal", label: "Writing the internal spec for the dev team…" },
      { id: "client", label: "Writing the client document in plain English…" },
      { id: "jargon", label: "Checking the client copy for jargon…" },
      { id: "save", label: "Adding the hours and saving…" },
    ],
  },
  saveScope: {
    title: "Saving your changes",
    stages: [{ id: "save", label: "Saving a new version of the scope…" }],
  },
  restore: {
    title: "Restoring that version",
    stages: [{ id: "save", label: "Making it the current scope…" }],
  },
};

// The whole 4-step workflow lives here. Each step's data is kept in state,
// so the user can click back to an earlier step without losing anything.
export default function App() {
  const [step, setStep] = useState(0);
  const [briefId, setBriefId] = useState(null);
  const [needs, setNeeds] = useState(null);
  const [questions, setQuestions] = useState([]);
  const [scope, setScope] = useState(null);
  const [documents, setDocuments] = useState(null);
  const [versions, setVersions] = useState([]); // Scope history, newest first
  const [busyTask, setBusyTask] = useState(null); // One of TASKS, or null when idle
  const [progress, setProgress] = useState(null); // Latest { stage, message } streamed by the server
  const [error, setError] = useState(null);
  const busy = busyTask !== null;
  const alertRef = useRef(null); // Points at the error banner so we can scroll to it

  // Each time the step changes, jump back to the top so the new step is seen from its start.
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [step]);

  // If something fails, bring the message into view: the user may be scrolled down by the button.
  useEffect(() => {
    if (error && alertRef.current) {
      alertRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [error]);

  // Highest step the user has unlocked (used by the stepper).
  let unlockedStep = 0;
  if (needs) unlockedStep = 1;
  if (scope) unlockedStep = 2;
  if (documents) unlockedStep = 3;

  // Runs an API task with the loading panel and catches any error for display.
  // Returns true if it worked, so callers can react (e.g. close the editor).
  async function runTask(task, work) {
    setBusyTask(task);
    setProgress(null);
    setError(null);
    try {
      await work();
      return true;
    } catch (taskError) {
      setError(taskError.message);
      return false;
    } finally {
      setBusyTask(null);
      setProgress(null);
    }
  }

  // Reloads the scope history. It's extra information, so a failure here
  // shouldn't block the user; we just keep the old list.
  async function refreshVersions(id) {
    try {
      setVersions(await listScopeVersions(id));
    } catch {
      // Ignore: the scope itself is already saved and shown.
    }
  }

  // Any time the scope changes (new AI scope, edit, restore), documents made
  // from the old scope are out of date: the backend clears them, so do we.
  function showNewScope(newScope) {
    setScope(newScope);
    setDocuments(null);
    refreshVersions(newScope.brief_id);
  }

  function handleAnalyse(input) {
    // Clear the previous brief's results first, so a failed run can't leave
    // the new brief id paired with the old brief's needs or scope.
    setNeeds(null);
    setQuestions([]);
    setScope(null);
    setDocuments(null);
    setVersions([]);
    runTask(TASKS.analyse, async () => {
      const created = await createBrief(input);
      setBriefId(created.brief_id);
      const extracted = await extractNeeds(created.brief_id);
      const loadedQuestions = await getQuestions(created.brief_id);
      setNeeds(extracted);
      setQuestions(loadedQuestions);
      setStep(1);
    });
  }

  // answersById = { budget: "About $20k", ... } — empty answers are skipped.
  function handleGenerateScope(answersById) {
    runTask(TASKS.scope, async () => {
      const answers = [];
      for (const [questionId, answer] of Object.entries(answersById)) {
        if (answer.trim() !== "") answers.push({ question_id: questionId, answer: answer.trim() });
      }
      if (answers.length > 0) {
        setQuestions(await saveAnswers(briefId, answers));
      }
      showNewScope(await createPlan(briefId, setProgress)); // setProgress receives each live update
      setStep(2);
    });
  }

  // Used by "Create documents" (step 3) and "Regenerate" (step 4).
  function handleCreateDocuments() {
    runTask(TASKS.documents, async () => {
      setDocuments(await createDocuments(briefId, setProgress));
      setStep(3);
    });
  }

  // draft = { high_level, detailed } from the editor. Resolves true if saved.
  function handleSaveScope(draft) {
    return runTask(TASKS.saveScope, async () => {
      showNewScope(await updateScope(briefId, draft));
    });
  }

  function handleRestoreVersion(version) {
    runTask(TASKS.restore, async () => {
      showNewScope(await restoreScopeVersion(briefId, version));
    });
  }

  function handleStartOver() {
    setStep(0);
    setBriefId(null);
    setNeeds(null);
    setQuestions([]);
    setScope(null);
    setDocuments(null);
    setVersions([]);
    setError(null);
  }

  return (
    <div className="app">
      <header className="topbar">
        <span className="wordmark" aria-label="ScopeAI">
          Scope<em>AI</em>
        </span>
        <span className="topbar-meta mono">Brief → Scope → Docs</span>
        {briefId ? (
          <button type="button" className="button button-ghost" onClick={handleStartOver} disabled={busy}>
            New brief
          </button>
        ) : (
          <span className="topbar-spacer" />
        )}
      </header>

      {step === 0 && (
        <section className="hero" aria-labelledby="hero-title">
          <p className="eyebrow mono">AI scoping for agencies</p>
          <h1 id="hero-title" className="hero-title">
            Rough brief in. <em>Clear scope</em> out.
          </h1>
          <p className="hero-lede">
            Paste call notes or drop in a PDF. ScopeAI pulls out what the client needs, asks about the gaps,
            and writes a scope with real hours, plus a plain-English proposal the client can sign off.
          </p>
        </section>
      )}

      <Stepper steps={STEPS} current={step} unlocked={unlockedStep} onSelect={setStep} disabled={busy} />

      <main className="content">
        {busyTask && (
          <BusyBanner title={busyTask.title} stages={busyTask.stages} live={busyTask.live} progress={progress} />
        )}
        {error && (
          <div className="alert" role="alert" ref={alertRef}>
            <strong>Something went wrong.</strong> {error}
          </div>
        )}

        {/* key={step} remounts the step so its entrance animation plays on every step change */}
        <div key={step} className={busy ? "step-body is-busy" : "step-body"} aria-busy={busy}>
          {step === 0 && <UploadStep onAnalyse={handleAnalyse} busy={busy} />}
          {step === 1 && needs && (
            <QuestionsStep needs={needs} questions={questions} onGenerateScope={handleGenerateScope} busy={busy} />
          )}
          {step === 2 && scope && (
            <ScopeStep
              scope={scope}
              versions={versions}
              onCreateDocuments={handleCreateDocuments}
              onSaveScope={handleSaveScope}
              onRestore={handleRestoreVersion}
              busy={busy}
            />
          )}
          {step === 3 && documents && (
            <DocumentsStep briefId={briefId} documents={documents} onRegenerate={handleCreateDocuments} busy={busy} />
          )}
        </div>
      </main>

      <footer className="footer mono">
        <span>ScopeAI</span>
        <span>Scopes, not sprint plans.</span>
      </footer>
    </div>
  );
}
