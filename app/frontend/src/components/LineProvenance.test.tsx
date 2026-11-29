import { afterEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { LineImport } from "./LineImport";

afterEach(() => vi.restoreAllMocks());

it("requires an explicit date order before using a split-column sample window", async () => {
  const first = { Date: "07/29/2020", Time: "0.5" };
  const last = { Date: "07/30/2020", Time: "0.25" };
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    let body: unknown = { profiles: [], fields: {}, fault_modes: {}, alarm_codes: [] };
    if (String(url).endsWith("/inspect"))
      body = { sensors: ["Date", "Time"], alarms: ["时间", "报警码"], first, last };
    if (String(url).endsWith("/sample-window")) {
      expect(JSON.parse(String(init?.body))).toEqual({sensor_date_order: "MDY",
        first: {date: first.Date, time: first.Time}, last: {date: last.Date, time: last.Time}});
      body = {start: "2020-07-29T12:00:00", end: "2020-07-30T06:00:00"};
    }
    return new Response(JSON.stringify(body));
  });
  render(<LineImport apiKey="test" onImported={vi.fn()} onClose={vi.fn()} onUnauthorized={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("传感器 CSV 内容"), {target: {value: "Date,Time\n07/29/2020,0.5"}});
  fireEvent.change(screen.getByLabelText("报警 CSV 内容"), {target: {value: "时间,报警码"}});
  fireEvent.click(screen.getByText("读取表头"));
  expect(await screen.findByLabelText("采样时间列")).toHaveValue("Time");
  expect(screen.getByLabelText("单独的采样日期列")).toHaveValue("Date");
  expect(screen.getByLabelText("日期顺序")).toBeInvalid();
  const button = screen.getByText("采用文件首末采样时间");
  expect(button).toBeDisabled();
  fireEvent.change(screen.getByLabelText("日期顺序"), {target: {value: "MDY"}});
  fireEvent.click(button);
  await waitFor(() => expect(screen.getByLabelText("结束时间")).toHaveValue("2020-07-30T06:00:00"));
  expect(screen.getByLabelText("开始时间")).toHaveValue("2020-07-29T12:00:00");
  expect(fetch).toHaveBeenCalledTimes(3);
});

it.each([true, false])(
  "asks for the data source and automatically marks the built-in rehearsal (use example %s)",
  async (example) => {
    const config = {
      profiles: [],
      fields: {},
      fault_modes: {},
      alarm_codes: [],
    };
    const inspection = {
      known_rehearsal: example,
      sensors: ["时间", "张力"],
      alarms: ["时间", "报警码"],
      first: { 时间: "2026-01-01 08:00" },
      last: { 时间: "2026-01-01 08:05" },
    };
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async (url) =>
        new Response(
          JSON.stringify(String(url).endsWith("/config") ? config : inspection),
        ),
    );
    render(
      <LineImport
        apiKey="QA"
        onImported={vi.fn()}
        onUnauthorized={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    if (example) fireEvent.click(screen.getByText("填入涂布线演练数据"));
    else {
      fireEvent.change(screen.getByLabelText("传感器 CSV 内容"), {
        target: { value: "时间,张力\n2026-01-01 08:00,100" },
      });
      fireEvent.change(screen.getByLabelText("报警 CSV 内容"), {
        target: { value: "时间,报警码" },
      });
    }
    fireEvent.click(screen.getByText("读取表头"));
    const source = await screen.findByLabelText("数据来源");
    expect(source).toHaveValue(example ? "rehearsal" : "");
    const plant = screen.getByRole("option", {name: "现场数据"});
    if (example) {
      expect(plant).toBeDisabled();
      expect(screen.getByText(/两份 CSV 匹配内置演练/)).toBeInTheDocument();
    } else {
      expect(source).toBeInvalid();
      expect(plant).toBeEnabled();
      fireEvent.change(source, {target:{value:"plant"}});
      expect(source).toHaveValue("plant");
    }
  },
);
