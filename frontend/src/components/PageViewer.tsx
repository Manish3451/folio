/**
 * The hero of the document screen: a rendered page with a box around every value read from it.
 *
 *   PageDetail.image_url ─▶ <img>            fields[].box (0..1) ─▶ <BoxOverlay> buttons on top
 *   click a box ─▶ onSelect(key) ─▶ the field list highlights that field, and the other way round
 */
import { useEffect, useRef } from "react";
import type { Box, PageDetail } from "../api/types";
import { boxStyle, describeBox, normalizeBox } from "./geometry";
import { Button, Spinner } from "./ui";

export interface OverlayBox {
  key: string;
  box: Box | null;
  label: string;
  fail?: boolean;
}

export function BoxOverlay({
  boxes,
  selected,
  onSelect,
}: {
  boxes: OverlayBox[];
  selected: string | null;
  onSelect: (key: string) => void;
}) {
  const refs = useRef(new Map<string, HTMLButtonElement>());
  useEffect(() => {
    if (selected) refs.current.get(selected)?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [selected]);

  return (
    <>
      {boxes.map((b) => {
        const box = normalizeBox(b.box);
        if (!box) return null;
        return (
          <button
            key={b.key}
            ref={(el) => {
              if (el) refs.current.set(b.key, el);
              else refs.current.delete(b.key);
            }}
            type="button"
            className={`ev-box${b.fail ? " fail" : ""}`}
            style={boxStyle(box)}
            data-label={b.label}
            aria-pressed={selected === b.key}
            aria-label={`${b.label}${b.fail ? ", a check failed" : ""}, box ${describeBox(box)}`}
            onClick={() => onSelect(b.key)}
          />
        );
      })}
    </>
  );
}

export function PageViewer({
  page,
  loading,
  filename,
  pageNumber,
  pageCount,
  onPage,
  boxes,
  selected,
  onSelect,
  note = "Boxes show where each value was read",
}: {
  page: PageDetail | undefined;
  loading: boolean;
  filename: string;
  pageNumber: number;
  pageCount: number;
  onPage: (n: number) => void;
  boxes: OverlayBox[];
  selected: string | null;
  onSelect: (key: string) => void;
  note?: string;
}) {
  const ratio = page && page.width > 0 && page.height > 0 ? `${page.width} / ${page.height}` : "8.5 / 11";
  return (
    <section className="pagebox" aria-label="Original page">
      <div className="tools">
        <span>
          Page {pageNumber} of {pageCount || "?"}
        </span>
        {pageCount > 1 ? (
          <span style={{ display: "inline-flex", gap: "var(--space-2xs)" }}>
            <Button aria-label="Previous page" disabled={pageNumber <= 1} onClick={() => onPage(pageNumber - 1)}>
              ‹
            </Button>
            <Button aria-label="Next page" disabled={pageNumber >= pageCount} onClick={() => onPage(pageNumber + 1)}>
              ›
            </Button>
          </span>
        ) : null}
        <span className="grow" />
        <span>{note}</span>
      </div>
      <div className="stock ev-page">
        {page?.image_url ? (
          <img src={page.image_url} alt={`Page ${pageNumber} of ${filename}`} />
        ) : (
          <div className="ev-blank" style={{ aspectRatio: ratio }}>
            {loading ? <Spinner /> : <span>No page image stored for this page.</span>}
          </div>
        )}
        {page ? <BoxOverlay boxes={boxes} selected={selected} onSelect={onSelect} /> : null}
      </div>
    </section>
  );
}
