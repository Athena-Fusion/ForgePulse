import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { emptyProfile } from "../lib/pilot";
import { SignalTrace } from "./SignalTrace";

afterEach(() => vi.restoreAllMocks());

it.each([1, null])("keeps measured endpoints across long gaps, with inferred cadence %s", async (period) => {
  const field = "web_tension_n";
  const profile = emptyProfile();
  profile.points[field] = {column: "张力", unit: "N", low: null, high: null, critical: false};
  const records = [0, 1, 17, 18].map((s, i) => ({kind: "sensor", row: i + 2,
    timestamp: `2026-01-01T00:00:${String(s).padStart(2, "0")}+00:00`,
    raw: {[field]: String(10+i)}, values: {[field]: 10+i},
    ...(i === 2 && period ? {gap_before_seconds: 16} : {})}));
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({
    page: 1, pages: 1, sensor_count: 4, sampling_period_seconds: period, alarm_count: 0,
    sensor_file: "采样.csv", alarm_file: "报警.csv", start: records[0].timestamp,
    end: records[3].timestamp, units: {[field]:"N"}, records,
  })));
  const {container} = render(<SignalTrace caseId="pilot-gap" profile={profile} apiKey="viewer"
    evidence={[]} onUnauthorized={vi.fn()}/>);
  const selector = await screen.findByLabelText("核对原始记录");
  const path = container.querySelector(".trace-line")?.getAttribute("d") || "";
  expect(path.match(/M/g)).toHaveLength(period ? 2 : 4);
  expect(container.querySelectorAll(".trace-dot")).toHaveLength(4);
  if (period) {
    expect(screen.getByText(/最长 16 秒/)).toBeInTheDocument();
    fireEvent.change(selector, {target:{value:"2"}});
    expect(screen.getByText("距上一条采样 16 秒。")).toBeInTheDocument();
  } else {
    expect(screen.getByText(/采样周期无法确定/)).toBeInTheDocument();
  }
});

it("plots observations on their measured scale without inventing a recipe band or highlighting exceedances", async () => {
  const field = "web_tension_n";
  const profile = emptyProfile();
  profile.points[field] = {column: "张力", unit: "N", critical: false};
  const stamp = "2026-01-01T00:00:00+00:00";
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({
    page:1, pages:1, start:stamp, end:stamp, units:{[field]:"N"}, sensor_count:1, alarm_count:0,
    records:[{kind:"sensor", row:2, timestamp:stamp, source_time:stamp, raw:{[field]:"999"}, values:{[field]:999}}],
  })));
  const {container} = render(<SignalTrace caseId="qa" apiKey="viewer" profile={profile}
    evidence={[]} onUnauthorized={vi.fn()} />);
  await screen.findByText("仅观察趋势 · 配方限值未提供");
  expect(container.querySelector(".trace-scale")).toHaveTextContent("999");
  expect(container.querySelector(".trace-dot")).not.toBeNull();
  expect(container.querySelector(".trace-band, .trace-limit, .trace-exceed, .trace-key-band")).toBeNull();
  expect(container.innerHTML).not.toMatch(/(?:Infinity|NaN)/);
});

it("separates missing readings, keeps zero, and traces a converted value and alarm to their original rows", async () => {
  const field = "web_tension_n";
  const profile = emptyProfile();
  profile.points[field] = {
    column: "张力点",
    unit: "kN",
    low: 0,
    high: 20,
    critical: false,
  };
  const stamp = (seconds: number) => "2026-01-01T00:00:0" + seconds + "+00:00";
  const sample = (i: number, n: number | null, raw: string) => ({
    kind: "sensor",
    row: i + 2,
    timestamp: stamp(i),
    source_time: "现场时刻" + i,
    values: { [field]: n },
    raw: { [field]: raw },
  });
  const alarm = {
    kind: "alarm",
    row: 7,
    timestamp: stamp(1),
    source_time: "本地时刻",
    code: "TEN-204",
    raw_code: "A9",
    message: "张力偏差",
    status: "发生",
  };
  vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(
      JSON.stringify({
        page: 1,
        pages: 1,
        sensor_count: 3,
        alarm_count: 1,
        sensor_file: "点位.csv",
        alarm_file: "工位报警.csv",
        start: stamp(0),
        end: stamp(2),
        units: { [field]: "N" },
        records: [
          sample(0, 0, "0.000"),
          sample(1, null, ""),
          alarm,
          sample(2, 30, "0.030"),
        ],
      }),
    ),
  );
  const { container } = render(
    <SignalTrace
      caseId="pilot-test"
      profile={profile}
      apiKey="viewer"
      evidence={[]}
      onUnauthorized={vi.fn()}
    />,
  );
  const picker = await screen.findByLabelText("核对原始记录");
  expect(
    container.querySelector(".trace-line")?.getAttribute("d")?.match(/M/g),
  ).toHaveLength(2);
  expect(screen.getByText("缺测 1 次")).toBeInTheDocument();
  expect(screen.getByText("越限 1 次")).toBeInTheDocument();
  expect(container.querySelector(".trace-source")).toHaveTextContent(
    "0.000 kN → 0 N",
  );
  fireEvent.change(picker, { target: { value: "2" } });
  expect(container.querySelector(".trace-source")).toHaveTextContent(
    "工位报警.csv · CSV 行 7",
  );
  expect(container.querySelector(".trace-source")).toHaveTextContent(
    "A9 → TEN-204",
  );
});
