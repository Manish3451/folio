import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { boxStyle, normalizeBox } from "./geometry";
import { BoxOverlay } from "./PageViewer";

describe("box geometry", () => {
  it("turns 0..1 fractions into CSS percentages", () => {
    expect(boxStyle({ left: 0.71, top: 0.86, right: 0.92, bottom: 0.89 })).toEqual({
      left: "71%",
      top: "86%",
      width: "21%",
      height: "3%",
    });
  });

  it("orders swapped corners and clamps to the page", () => {
    expect(normalizeBox({ left: 0.9, top: 1.2, right: -0.1, bottom: 0.5 })).toEqual({ left: 0, top: 0.5, right: 0.9, bottom: 1 });
  });

  it("drops boxes with no area or bad numbers", () => {
    expect(normalizeBox({ left: 0.2, top: 0.2, right: 0.2, bottom: 0.4 })).toBeNull();
    expect(normalizeBox({ left: Number.NaN, top: 0, right: 1, bottom: 1 })).toBeNull();
    expect(normalizeBox(null)).toBeNull();
  });
});

describe("BoxOverlay", () => {
  const boxes = [
    { key: "a", label: "vendor_name", box: { left: 0.1, top: 0.05, right: 0.5, bottom: 0.08 } },
    { key: "b", label: "total", box: { left: 0.71, top: 0.86, right: 0.92, bottom: 0.89 }, fail: true },
    { key: "c", label: "no box", box: null },
  ];

  it("draws one button per usable box, positioned by percentage", () => {
    render(<BoxOverlay boxes={boxes} selected="b" onSelect={() => undefined} />);
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(2);
    const total = screen.getByRole("button", { name: /total, a check failed/ });
    expect(total).toHaveStyle({ left: "71%", top: "86%", width: "21%", height: "3%" });
    expect(total).toHaveAttribute("aria-pressed", "true");
    expect(total).toHaveClass("fail");
    expect(screen.getByRole("button", { name: /vendor_name/ })).toHaveAttribute("aria-pressed", "false");
  });

  it("selects a field when its box is clicked", () => {
    const onSelect = vi.fn();
    render(<BoxOverlay boxes={boxes} selected={null} onSelect={onSelect} />);
    fireEvent.click(screen.getByRole("button", { name: /vendor_name/ }));
    expect(onSelect).toHaveBeenCalledWith("a");
  });
});
