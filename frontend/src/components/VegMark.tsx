export function VegMark({ type }: { type: string }) {
  const cls = type === "veg" ? "veg" : type === "egg" ? "egg" : "nonveg";
  const label = type === "veg" ? "Vegetarian" : type === "egg" ? "Contains egg" : "Non-vegetarian";
  return <span className={`vegmark ${cls}`} title={label} aria-label={label} />;
}

export function Spice({ level }: { level: number }) {
  return <span className="spice" title={`Spice ${level}/5`}>{level === 0 ? "no spice" : "🌶".repeat(level)}</span>;
}
