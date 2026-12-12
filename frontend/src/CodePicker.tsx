import { Code } from "./api";
import { flattenTree } from "./text";

/** A <select> of codes, indented to show the hierarchy. */
export default function CodePicker({
  codes,
  value,
  onChange,
  label,
  exclude,
  placeholder = "Choose a code…",
}: {
  codes: Code[];
  value: number | null;
  onChange: (id: number | null) => void;
  label: string;
  exclude?: Set<number>;
  placeholder?: string;
}) {
  return (
    <select
      aria-label={label}
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
    >
      <option value="">{placeholder}</option>
      {flattenTree(codes)
        .filter(({ item }) => !exclude?.has(item.id))
        .map(({ item, depth }) => (
          <option key={item.id} value={item.id}>
            {"  ".repeat(depth) + item.name}
          </option>
        ))}
    </select>
  );
}
