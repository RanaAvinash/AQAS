import { Case, Classification, ItemSet, QueryScope } from "./api";

export interface ScopeState {
  setId: string;
  caseId: string;
  attributeId: string;
  attributeValue: string;
}

export const EMPTY_SCOPE: ScopeState = {
  setId: "",
  caseId: "",
  attributeId: "",
  attributeValue: "",
};

export function toScope(s: ScopeState): QueryScope {
  const scope: QueryScope = {};
  if (s.setId) scope.set_id = Number(s.setId);
  if (s.caseId) scope.case_ids = [Number(s.caseId)];
  if (s.attributeId && s.attributeValue.trim()) {
    scope.attribute_id = Number(s.attributeId);
    scope.attribute_value = s.attributeValue.trim();
  }
  return scope;
}

export interface ScopeProps {
  sets: ItemSet[];
  cases: Case[];
  classifications: Classification[];
}

export function ScopeFields({
  value,
  onChange,
  sets,
  cases,
  classifications,
}: {
  value: ScopeState;
  onChange: (s: ScopeState) => void;
  sets: ItemSet[];
  cases: Case[];
  classifications: Classification[];
}) {
  const set = (patch: Partial<ScopeState>) => onChange({ ...value, ...patch });
  const attributes = classifications.flatMap((k) =>
    k.attributes.map((a) => ({ ...a, label: `${k.name}: ${a.name}` })),
  );
  return (
    <fieldset className="query-scope">
      <legend>Look in</legend>
      <label>
        Files
        <select value={value.setId} onChange={(e) => set({ setId: e.target.value })}>
          <option value="">All files</option>
          {sets.map((s) => (
            <option key={s.id} value={s.id}>
              Files in set “{s.name}”
            </option>
          ))}
        </select>
      </label>
      <label>
        Case
        <select value={value.caseId} onChange={(e) => set({ caseId: e.target.value })}>
          <option value="">Any case</option>
          {cases.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      {attributes.length > 0 && (
        <label>
          Cases where
          <select
            value={value.attributeId}
            onChange={(e) => set({ attributeId: e.target.value })}
            aria-label="Attribute"
          >
            <option value="">No attribute limit</option>
            {attributes.map((a) => (
              <option key={a.id} value={a.id}>
                {a.label}
              </option>
            ))}
          </select>
          {value.attributeId && (
            <input
              aria-label="Attribute value"
              placeholder="equals…"
              value={value.attributeValue}
              onChange={(e) => set({ attributeValue: e.target.value })}
            />
          )}
        </label>
      )}
    </fieldset>
  );
}
