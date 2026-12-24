import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Tabs } from "./Tabs";

function Harness() {
  const [v, setV] = useState("team");
  return (
    <Tabs
      label="Settings"
      value={v}
      onChange={setV}
      items={[
        { key: "team", label: "Team" },
        { key: "usage", label: "Billing and usage" },
        { key: "providers", label: "Providers" },
      ]}
    />
  );
}

describe("Tabs", () => {
  it("moves with the arrow keys and wraps around", () => {
    render(<Harness />);
    const team = screen.getByRole("tab", { name: "Team" });
    expect(team).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(team, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Billing and usage" })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(screen.getByRole("tab", { name: "Billing and usage" }), { key: "End" });
    expect(screen.getByRole("tab", { name: "Providers" })).toHaveFocus();
    fireEvent.keyDown(screen.getByRole("tab", { name: "Providers" }), { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Team" })).toHaveAttribute("aria-selected", "true");
  });
});
