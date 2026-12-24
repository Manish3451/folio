/**
 * Evidence boxes arrive as fractions of the page (0..1, top-left origin), so they can be drawn over the
 * page image at ANY display size with plain CSS percentages:
 *
 *   box {left .71, top .86, right .92, bottom .89}
 *        ─▶ style {left 71%, top 86%, width 21%, height 3%}     (of the image's box)
 *
 *   ┌──────────── page image ────────────┐
 *   │                                    │
 *   │                     ┌────────┐ 86% │
 *   │                     │1,690.20│     │
 *   │                     └────────┘ 89% │
 *   └────────────────────71%──────92%────┘
 */
import type { Box } from "../api/types";

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

/** Put corners in order and inside the page; null when the box is unusable (NaN or no area). */
export function normalizeBox(b: Box | null | undefined): Box | null {
  if (!b) return null;
  const xs = [b.left, b.right].map(Number);
  const ys = [b.top, b.bottom].map(Number);
  if ([...xs, ...ys].some((v) => !Number.isFinite(v))) return null;
  const left = clamp01(Math.min(xs[0]!, xs[1]!));
  const right = clamp01(Math.max(xs[0]!, xs[1]!));
  const top = clamp01(Math.min(ys[0]!, ys[1]!));
  const bottom = clamp01(Math.max(ys[0]!, ys[1]!));
  if (right - left <= 0 || bottom - top <= 0) return null;
  return { left, top, right, bottom };
}

export interface BoxStyle {
  left: string;
  top: string;
  width: string;
  height: string;
}

const pct = (x: number) => `${+(x * 100).toFixed(3)}%`;

export function boxStyle(b: Box): BoxStyle {
  return { left: pct(b.left), top: pct(b.top), width: pct(b.right - b.left), height: pct(b.bottom - b.top) };
}

/** "0.71 to 0.92" style text used in labels and the screen-reader description of a box. */
export function describeBox(b: Box): string {
  return `left ${b.left.toFixed(2)}, top ${b.top.toFixed(2)}, right ${b.right.toFixed(2)}, bottom ${b.bottom.toFixed(2)}`;
}
