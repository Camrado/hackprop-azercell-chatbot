import type { Fixture } from "../types";

interface Props { fixtures: Fixture[]; value: string; label: string; onChange: (name: string) => void }

export function FixturePicker({ fixtures, value, label, onChange }: Props) {
  const current = fixtures.find((f) => f.name === value);
  return (
    <label className="picker">
      <span className="picker__label">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} title={current?.description}>
        {fixtures.map((f) => <option key={f.name} value={f.name}>{f.label}</option>)}
      </select>
    </label>
  );
}
