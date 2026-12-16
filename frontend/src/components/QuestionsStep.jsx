import { useState } from "react";

// Shows one labelled list, or a quiet "None mentioned" line.
function NeedsList({ title, items }) {
  return (
    <div className="needs-group">
      <h4 className="mono">{title}</h4>
      {items.length > 0 ? (
        <ul>
          {items.map((item, index) => (
            <li key={`${index}-${item}`}>{item}</li>
          ))}
        </ul>
      ) : (
        <p className="muted small">None mentioned</p>
      )}
    </div>
  );
}

// Step 2: what we took from the brief, plus questions about the gaps.
export default function QuestionsStep({ needs, questions, onGenerateScope, busy }) {
  // Start each answer box with any answer that was already saved.
  const [answers, setAnswers] = useState(() => {
    const initial = {};
    for (const question of questions) initial[question.id] = question.answer || "";
    return initial;
  });

  function updateAnswer(questionId, value) {
    setAnswers({ ...answers, [questionId]: value });
  }

  function handleSubmit(event) {
    event.preventDefault();
    onGenerateScope(answers);
  }

  return (
    <div className="stack">
      <section className="card">
        <p className="eyebrow mono">Step 02</p>
        <h2>What we understood</h2>
        <div className="needs-grid">
          <NeedsList title="Goals" items={needs.goals} />
          <NeedsList title="Target users" items={needs.target_users} />
          <NeedsList title="Must-have features" items={needs.must_have_features} />
          <NeedsList title="Nice-to-have features" items={needs.nice_to_have_features} />
          <NeedsList title="Integrations" items={needs.integrations} />
          <div className="needs-group">
            <h4 className="mono">Budget &amp; deadline</h4>
            <p>
              <span className="muted">Budget</span> {needs.budget || "Not mentioned"}
            </p>
            <p>
              <span className="muted">Deadline</span> {needs.deadline || "Not mentioned"}
            </p>
          </div>
        </div>
      </section>

      <form className="card" onSubmit={handleSubmit}>
        <h2>Clarifying questions</h2>
        <p className="muted">Answer what you can. Anything left blank becomes a stated assumption in the scope.</p>
        <ol className="questions">
          {questions.map((question, index) => (
            <li className="field question" key={question.id}>
              <span className="question-number mono" aria-hidden="true">
                {String(index + 1).padStart(2, "0")}
              </span>
              <div className="question-body">
                <label htmlFor={`answer-${question.id}`}>{question.question}</label>
                <p className="muted small">{question.why_it_matters}</p>
                <textarea
                  id={`answer-${question.id}`}
                  rows={2}
                  value={answers[question.id] || ""}
                  onChange={(event) => updateAnswer(question.id, event.target.value)}
                  placeholder="Optional"
                />
              </div>
            </li>
          ))}
        </ol>
        <div className="actions">
          <button type="submit" className="button button-primary" disabled={busy}>
            Generate scope
            <span className="button-arrow" aria-hidden="true">→</span>
          </button>
        </div>
      </form>
    </div>
  );
}
