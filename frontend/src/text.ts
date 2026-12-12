/**
 * The backend stores coding offsets in Unicode code points, while the DOM
 * measures text in UTF-16 code units. These helpers convert between them.
 */

/** Number of code points in the first `utf16Index` code units of `text`. */
export function utf16ToCodePoint(text: string, utf16Index: number): number {
  let cp = 0;
  for (let i = 0; i < utf16Index && i < text.length; i++) {
    const c = text.charCodeAt(i);
    // Count a surrogate pair once, on its high half.
    if (c < 0xdc00 || c > 0xdfff) cp++;
  }
  return cp;
}

export interface Segment {
  text: string;
  start: number;
  end: number;
  codeIds: number[];
  annotationIds: number[];
}

interface Span {
  start: number;
  end: number;
}

/** Split text into runs that share the same set of codes and annotations. */
export function segment(
  text: string,
  refs: (Span & { code_id: number })[],
  annotations: (Span & { id: number })[] = [],
): Segment[] {
  const chars = Array.from(text);
  const bounds = new Set<number>([0, chars.length]);
  for (const r of [...refs, ...annotations]) {
    bounds.add(Math.min(r.start, chars.length));
    bounds.add(Math.min(r.end, chars.length));
  }
  const points = [...bounds].sort((a, b) => a - b);
  const segments: Segment[] = [];
  for (let i = 0; i < points.length - 1; i++) {
    const [start, end] = [points[i], points[i + 1]];
    const codeIds = [
      ...new Set(refs.filter((r) => r.start <= start && r.end >= end).map((r) => r.code_id)),
    ];
    const annotationIds = annotations
      .filter((a) => a.start <= start && a.end >= end)
      .map((a) => a.id);
    segments.push({ text: chars.slice(start, end).join(""), start, end, codeIds, annotationIds });
  }
  return segments;
}

export interface TreeNode<T> {
  item: T;
  depth: number;
}

/** Flatten parent/child items into display order with depth. */
export function flattenTree<T extends { id: number; parent_id: number | null; name: string }>(
  items: T[],
): TreeNode<T>[] {
  const byParent = new Map<number | null, T[]>();
  for (const item of items) {
    const list = byParent.get(item.parent_id) ?? [];
    list.push(item);
    byParent.set(item.parent_id, list);
  }
  const out: TreeNode<T>[] = [];
  const walk = (parent: number | null, depth: number) => {
    const children = (byParent.get(parent) ?? []).sort((a, b) => a.name.localeCompare(b.name));
    for (const child of children) {
      out.push({ item: child, depth });
      walk(child.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

/** Ids of an item and all its descendants. */
export function descendantIds<T extends { id: number; parent_id: number | null }>(
  items: T[],
  id: number,
): Set<number> {
  const ids = new Set([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const item of items) {
      if (item.parent_id !== null && ids.has(item.parent_id) && !ids.has(item.id)) {
        ids.add(item.id);
        grew = true;
      }
    }
  }
  return ids;
}
