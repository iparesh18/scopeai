// A two-option switch (tabs) with a pill that slides behind the selected option.
// options = [{ value: "text", label: "Paste text" }, { value: "pdf", label: "Upload PDF" }]
export default function Segmented({ label, options, value, onChange }) {
  const selectedIndex = Math.max(0, options.findIndex((option) => option.value === value));

  return (
    <div className="segmented" role="tablist" aria-label={label} style={{ "--count": options.length }}>
      <span
        className="segmented-pill"
        aria-hidden="true"
        style={{ transform: `translateX(${selectedIndex * 100}%)` }}
      />
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="tab"
          aria-selected={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
