import type { JsonValue } from "../types/researchLab";
import { Button, SelectInput, TextInput } from "./ui";
import { humanize } from "../lib/format";

const choices: Record<string, string[]> = { partition: ["development", "validation", "test", "external_test"] };

export default function ResearchTableEditor({ value, template, onChange }: { value?: JsonValue; template?: JsonValue; onChange: (v: JsonValue) => void }) {
  const example = Array.isArray(template) ? template[0] : template;
  if (!example || typeof example !== "object" || Array.isArray(example)) return null;
  const keys = Object.keys(example);
  const arrayMode = Array.isArray(template);
  const data = arrayMode ? (Array.isArray(value) ? value : []) : [value ?? {}];
  const update = (index: number, key: string, next: JsonValue) => {
    const rows = data.map((row, i) => i === index ? { ...(row as Record<string, JsonValue>), [key]: next } : row);
    onChange(arrayMode ? rows : rows[0]);
  };
  return <div className="space-y-3"><div className="max-h-[32rem] overflow-auto rounded-lg border border-line">
    {data.length ? data.map((row, i) => <fieldset key={i} className="grid gap-3 border-b border-line p-3 sm:grid-cols-2 lg:grid-cols-3"><legend className="px-2 text-xs font-medium">{arrayMode ? `Study row ${i + 1}` : "Structured fields"}</legend>{keys.map(key => {
      const current = (row as Record<string, JsonValue>)[key];
      const model = example[key];
      const numeric = typeof model === "number" || ["label", "quality", "prediction_a", "prediction_b", "outcome"].includes(key);
      const inputId = `research-row-${i}-${key}`;
      return <label key={key} htmlFor={inputId} className="min-w-0 text-xs text-ink-2">{humanize(key)}
        {typeof model === "boolean" ? <input id={inputId} type="checkbox" checked={current === true} onChange={e => update(i, key, e.target.checked)} className="ml-2 accent-[var(--mt-accent)]" /> : choices[key] ? <SelectInput id={inputId} value={String(current ?? model)} onChange={e => update(i, key, e.target.value)}>{choices[key].map(c => <option key={c}>{c}</option>)}</SelectInput> : <TextInput id={inputId} type={numeric ? "number" : "text"} step={numeric ? "any" : undefined} value={current === null || current === undefined ? "" : String(current)} maxLength={256} onChange={e => update(i, key, e.target.value === "" && numeric ? null : numeric ? Number(e.target.value) : e.target.value)} />}
      </label>;
    })}{arrayMode && <Button size="sm" onClick={() => onChange(data.filter((_, index) => index !== i))}>Remove row {i + 1}</Button>}</fieldset>) : <p className="p-3 text-xs text-ink-3">Add a study row to enter pseudonyms, source hashes and measurements.</p>}
  </div>{arrayMode && <Button size="sm" disabled={data.length >= 500} onClick={() => onChange([...data, { ...example }])}>Add study row</Button>}</div>;
}
