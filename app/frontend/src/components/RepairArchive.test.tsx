import { afterEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { RepairArchive } from "./RepairArchive";

const record = {
  case_id: "pilot-a",
  title: "干燥二段复查",
  line: "甲线",
  station: "烘箱",
  revision: 2,
  status: "unresolved",
  cause: "",
  action: "复查测温接头",
  verification: "等待下一班复测",
  engineer: "吴工",
  ruled_out: "",
  fault_mode_id: "",
  recorded: "2026-11-20T02:00:00Z",
};
const page = {
  source: "pilot",
  total: 1,
  locations: [{ line: "甲线", station: "烘箱" }],
  items: [record],
};
const response = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200 });
afterEach(() => vi.restoreAllMocks());

it("loads on demand, filters the latest records, and opens the chosen source", async () => {
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(response(page));
  // Fetch responses must carry a fresh body for each filter.
  fetch.mockImplementation(async (request) => {
    const url = new URL(String(request));
    return response(
      url.searchParams.get("q") === "无匹配"
        ? { ...page, total: 0, items: [] }
        : page,
    );
  });
  const select = vi.fn();
  render(
    <RepairArchive
      apiKey="view"
      modes={{}}
      initialSource="pilot"
      revision={1}
      onSelect={select}
      onUnauthorized={vi.fn()}
    />,
  );
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "检索维修记录" }));
  await screen.findByText("干燥二段复查");
  fireEvent.change(screen.getByLabelText("筛选产线"), {
    target: { value: "甲线" },
  });
  await screen.findByText("干燥二段复查");
  fireEvent.change(screen.getByLabelText("筛选工位"), {
    target: { value: "烘箱" },
  });
  await screen.findByText("干燥二段复查");
  fireEvent.change(screen.getByLabelText("记录状态"), {
    target: { value: "unresolved" },
  });
  await screen.findByText("干燥二段复查");
  fireEvent.click(screen.getByRole("button", { name: "打开来源案例" }));
  expect(select).toHaveBeenCalledWith("pilot-a");
  fireEvent.change(screen.getByLabelText("关键词"), {
    target: { value: "无匹配" },
  });
  fireEvent.click(screen.getByRole("button", { name: "搜索" }));
  await screen.findByText("没有符合当前条件的维修记录。");
  const query = new URL(String(fetch.mock.calls.at(-1)![0])).searchParams;
  expect(Object.fromEntries(query)).toMatchObject({
    source: "pilot",
    status: "unresolved",
    line: "甲线",
    station: "烘箱",
    q: "无匹配",
    offset: "0",
  });
});

it("discards late results from the previous source", async () => {
  let resolvePilot!: (value: Response) => void;
  const fetch = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (request) => {
      if (new URL(String(request)).searchParams.get("source") === "pilot")
        return new Promise<Response>((resolve) => {
          resolvePilot = resolve;
        });
      return response({ source: "demo", total: 0, items: [], locations: [] });
    });
  render(
    <RepairArchive
      apiKey="view"
      modes={{}}
      initialSource="pilot"
      revision={0}
      onSelect={vi.fn()}
      onUnauthorized={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "检索维修记录" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
  fireEvent.change(screen.getByLabelText("案例来源"), {
    target: { value: "demo" },
  });
  await screen.findByText("该来源尚无维修回填。");
  resolvePilot(response(page));
  await waitFor(() =>
    expect(screen.getByRole("status")).toHaveTextContent("演示案例"),
  );
  expect(screen.queryByText("干燥二段复查")).toBeNull();
});
