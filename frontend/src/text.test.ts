import { describe, expect, it } from "vitest";
import { descendantIds, flattenTree, segment, utf16ToCodePoint } from "./text";

describe("utf16ToCodePoint", () => {
  it("counts surrogate pairs once", () => {
    const text = "a😊b";
    expect(text.length).toBe(4);
    expect(utf16ToCodePoint(text, 1)).toBe(1);
    expect(utf16ToCodePoint(text, 3)).toBe(2);
    expect(utf16ToCodePoint(text, 4)).toBe(3);
  });
});

describe("segment", () => {
  it("splits on reference boundaries in code points", () => {
    const segs = segment("ab😊cd", [
      { code_id: 1, start: 1, end: 3 },
      { code_id: 2, start: 2, end: 5 },
    ]);
    expect(segs.map((s) => [s.text, s.codeIds])).toEqual([
      ["a", []],
      ["b", [1]],
      ["😊", [1, 2]],
      ["cd", [2]],
    ]);
  });

  it("returns the whole text when nothing is coded", () => {
    expect(segment("hello", [])).toEqual([
      { text: "hello", start: 0, end: 5, codeIds: [], annotationIds: [] },
    ]);
  });

  it("marks annotated runs", () => {
    const segs = segment("hello world", [], [{ id: 7, start: 6, end: 11 }]);
    expect(segs.map((s) => [s.text, s.annotationIds])).toEqual([
      ["hello ", []],
      ["world", [7]],
    ]);
  });
});

describe("tree helpers", () => {
  const items = [
    { id: 1, parent_id: null, name: "Wellbeing" },
    { id: 2, parent_id: 1, name: "Support" },
    { id: 3, parent_id: 2, name: "Peers" },
    { id: 4, parent_id: null, name: "Pay" },
  ];

  it("flattens in alphabetical display order with depth", () => {
    expect(flattenTree(items).map((n) => [n.item.name, n.depth])).toEqual([
      ["Pay", 0],
      ["Wellbeing", 0],
      ["Support", 1],
      ["Peers", 2],
    ]);
  });

  it("finds descendants", () => {
    expect([...descendantIds(items, 1)].sort()).toEqual([1, 2, 3]);
  });
});
