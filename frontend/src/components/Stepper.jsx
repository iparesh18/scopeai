// The 4-step progress bar. Steps the user has already reached can be clicked to go back.
// A hairline under the steps fills up to the current step.
export default function Stepper({ steps, current, unlocked, onSelect, disabled }) {
  const progress = (current + 1) / steps.length; // 0.25, 0.5, 0.75 or 1

  return (
    <nav className="stepper" aria-label="Workflow steps">
      <ol>
        {steps.map((label, index) => {
          let state = "locked";
          if (index === current) state = "current";
          else if (index <= unlocked) state = "done";
          return (
            <li key={label} className={`step step-${state}`}>
              <button
                type="button"
                onClick={() => onSelect(index)}
                disabled={disabled || index > unlocked}
                aria-current={index === current ? "step" : undefined}
              >
                <span className="step-number mono">{String(index + 1).padStart(2, "0")}</span>
                <span className="step-label">{label}</span>
              </button>
            </li>
          );
        })}
      </ol>
      <div className="stepper-track" aria-hidden="true">
        <span className="stepper-fill" style={{ transform: `scaleX(${progress})` }} />
      </div>
    </nav>
  );
}
