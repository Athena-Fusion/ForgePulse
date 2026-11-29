import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { MaterialReview } from "./MaterialReview";
import type { MaterialTrace } from "../lib/pilot";

const instant = "2026-01-01T17:00:00.123456+00:00";
const trace: MaterialTrace = {
  file: "台账.csv",
  line: "甲线",
  station: "涂布",
  total_rows: 8,
  station_rows: 7,
  window: { start: "2026-01-01T16:55:00+00:00", end: instant },
  gaps: [],
  overlaps: [],
  end_record_count: 1,
  matches: Array.from({ length: 7 }, (_, i) => ({
    roll_id: "卷" + (i + 1),
    batch: "乙",
    row: i + 2,
    start: instant,
    end: instant,
    original_start: "2026-01-02 01:00:00.123456",
    original_end: "2026-01-02 07:00",
  })),
};
it("retains the plant-local date and subsecond precision at the incident end", () => {
  render(<MaterialReview trace={trace} offset="+08:00" />);
  expect(
    screen.getAllByText("2026-01-02 01:00:00.123456（末次采样）"),
  ).toHaveLength(6);
  expect(screen.queryByText("卷7")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  expect(screen.getByText("卷7")).toBeInTheDocument();
  expect(screen.getByText("台账第 8 行")).toBeInTheDocument();
});
it("distinguishes an absent ledger from a supplied ledger with no coverage", () => {
  const ui = render(<MaterialReview offset="+08:00" />);
  expect(screen.getByText(/未附卷料台账/)).toBeInTheDocument();
  ui.rerender(
    <MaterialReview
      trace={{
        ...trace,
        matches: [],
        gaps: [trace.window],
        end_record_count: 0,
      }}
      offset="+08:00"
    />,
  );
  expect(screen.getByText("0 个卷号与事故窗口相交")).toBeInTheDocument();
  expect(screen.getByText(/台账空档/)).toBeInTheDocument();
  expect(screen.getByText(/末次采样时刻缺少对应卷号/)).toBeInTheDocument();
});
