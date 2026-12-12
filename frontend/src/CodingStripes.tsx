import { RefObject, useCallback, useLayoutEffect, useState } from "react";

export interface StripeItem {
  key: string;
  label: string;
  color: string;
  spans: { start: number; end: number }[];
}

interface Bar {
  top: number;
  height: number;
}

/** Find the text node and UTF-16 offset for a code point offset inside `root`. */
function locate(root: HTMLElement, cpOffset: number): [Text, number] | null {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let seen = 0;
  let node: Text | null;
  let last: Text | null = null;
  while ((node = walker.nextNode() as Text | null)) {
    const chars = Array.from(node.data);
    if (cpOffset <= seen + chars.length) {
      return [node, chars.slice(0, cpOffset - seen).join("").length];
    }
    seen += chars.length;
    last = node;
  }
  return last ? [last, last.data.length] : null;
}

function measure(scroller: HTMLElement, text: HTMLElement, start: number, end: number): Bar | null {
  const a = locate(text, start);
  const b = locate(text, end);
  if (!a || !b) return null;
  const range = document.createRange();
  range.setStart(a[0], a[1]);
  range.setEnd(b[0], b[1]);
  // Layout APIs are missing in non-browser environments such as jsdom.
  if (typeof range.getClientRects !== "function") return null;
  const rects = Array.from(range.getClientRects()).filter((r) => r.height > 0);
  if (rects.length === 0) return null;
  const origin = scroller.getBoundingClientRect().top - scroller.scrollTop;
  const top = Math.min(...rects.map((r) => r.top)) - origin;
  const bottom = Math.max(...rects.map((r) => r.bottom)) - origin;
  return { top, height: Math.max(bottom - top, 4) };
}

/**
 * Coloured bars in a margin beside the text, one lane per code or case,
 * showing where each is applied. Labels run vertically from the first bar.
 */
export default function CodingStripes({
  scrollerRef,
  textRef,
  items,
  version,
}: {
  scrollerRef: RefObject<HTMLElement | null>;
  textRef: RefObject<HTMLElement | null>;
  items: StripeItem[];
  /** Changes whenever the rendered text changes, to trigger re-measuring. */
  version: unknown;
}) {
  const [bars, setBars] = useState<Bar[][]>([]);

  const recompute = useCallback(() => {
    const scroller = scrollerRef.current;
    const text = textRef.current;
    if (!scroller || !text) return;
    setBars(
      items.map((item) =>
        item.spans
          .map((s) => measure(scroller, text, s.start, s.end))
          .filter((b): b is Bar => b !== null),
      ),
    );
  }, [items, scrollerRef, textRef]);

  useLayoutEffect(() => {
    recompute();
    const text = textRef.current;
    if (!text || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(recompute);
    observer.observe(text);
    return () => observer.disconnect();
  }, [recompute, version, textRef]);

  if (items.length === 0) return null;
  return (
    <div className="stripes" aria-label="Coding stripes" style={{ width: items.length * 22 }}>
      {items.map((item, lane) => (
        <div key={item.key} className="stripe-lane" style={{ left: lane * 22 }} title={item.label}>
          {(bars[lane] ?? []).map((bar, i) => (
            <div
              key={i}
              className="stripe-bar"
              style={{ top: bar.top, height: bar.height, background: item.color }}
            />
          ))}
          {bars[lane]?.[0] && (
            <span className="stripe-label" style={{ top: bars[lane][0].top, color: item.color }}>
              {item.label}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}
