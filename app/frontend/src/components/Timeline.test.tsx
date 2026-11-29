import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { makeDiagnosis } from "../__fixtures__/diagnosis";
import { emptyProfile } from "../lib/pilot";
import { Timeline } from "./Timeline";

it("uses the plant date and offset while preserving the timestamp and sampling precision", () => {
  const timestamp = "2026-04-04T01:15:03.125600+00:00";
  const diagnosis = makeDiagnosis({
    mapping_profile: { ...emptyProfile(), utc_offset: "-04:00" },
    timeline: [{
      timestamp, severity: "info", title: "web_edge_position_mm 实测趋势",
      detail: "web_edge_position_mm 实测上升 9", evidence_ids: [],
    }],
  });

  render(<Timeline diagnosis={diagnosis} onFocus={() => {}} />);

  expect(screen.getByText("产线时间 UTC-04:00")).toBeInTheDocument();
  const time = screen.getByTitle(timestamp);
  expect(time).toHaveAttribute("datetime", timestamp);
  expect(time).toHaveTextContent("2026-04-03");
  expect(time).toHaveTextContent("21:15:03.125600");
  expect(screen.getByText("卷材边缘位置 实测趋势")).toBeInTheDocument();
});
