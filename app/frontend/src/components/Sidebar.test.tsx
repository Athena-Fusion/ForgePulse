import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { Sidebar } from "./Sidebar";
import { makeCase } from "../__fixtures__/diagnosis";

describe("Sidebar", () => {
  it("renders the case list and selects on click", () => {
    const onSelect = vi.fn();
    const cases = [makeCase({ case_id: "C1", title_zh: "案例一" }), makeCase({ case_id: "C2", title_zh: "案例二" })];
    render(
      <Sidebar cases={cases} selectedCase="C1" onSelectCase={onSelect} displayedCase="C1" />,
    );
    expect(screen.getByRole("button", { name: /案例一/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /案例二/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /案例二/ }));
    expect(onSelect).toHaveBeenCalledWith("C2");
  });

  it("shows an empty state when there are no cases", () => {
    render(<Sidebar cases={[]} selectedCase="" onSelectCase={() => {}} displayedCase="C1" />);
    expect(screen.getByText("暂无可用案例")).toBeInTheDocument();
  });

  it("keeps the same case button and its focus while refreshing the list", () => {
    const items = [makeCase({ case_id: "C1", title_zh: "案例一" })];
    const props = { cases: items, selectedCase: "C1", displayedCase: "C1", onSelectCase: vi.fn() };
    const { rerender } = render(<Sidebar {...props} />);
    const selected = screen.getByRole("button", { name: /案例一/ });
    selected.focus();
    rerender(<Sidebar {...props} listPending />);
    expect(screen.getByRole("button", { name: /案例一/ })).toBe(selected);
    expect(selected).toHaveFocus();
    expect(selected).toHaveAttribute("aria-current", "page");
  });
});
