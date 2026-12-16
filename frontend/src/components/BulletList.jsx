// A titled bullet list. Keys use the position too, because the AI can repeat a line word for word.
export default function BulletList({ title, items }) {
  return (
    <section className="scope-section">
      <h3>{title}</h3>
      {items.length > 0 ? (
        <ul>
          {items.map((item, index) => (
            <li key={`${index}-${item}`}>{item}</li>
          ))}
        </ul>
      ) : (
        <p className="muted small">None</p>
      )}
    </section>
  );
}
