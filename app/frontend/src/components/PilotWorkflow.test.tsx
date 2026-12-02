import { afterEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { LineImport } from "./LineImport";
import { RepairLog } from "./RepairLog";
import { emptyProfile } from "../lib/pilot";

const config = {
  fields: { dryer_zone_2_temp_c: { units: ["°C", "°F"], low: 85, high: 93 } },
  alarm_codes: ["DRY-122"],
  fault_modes: {},
  profiles: [],
};
const inspection = {
  sensors: ["时间", "二区温度", "卷材张力"],
  alarms: ["时间", "报警码"],
  first: { 时间: "2026-01-12 08:00" },
  last: { 时间: "2026-01-12 08:06" },
};
const response = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status });
afterEach(() => vi.restoreAllMocks());

it("starts plant imports unbounded and reuses a plant template's zero limit only after confirmation", async () => {
  const profile = {
    ...emptyProfile(), line: "L1", station: "烘箱", recipe: "R1", sensor_time: "时间",
    points: {dryer_zone_2_temp_c: {column: "二区温度", unit: "°C", low: 0, high: 22, critical: false}},
  };
  const profiles = [
    {id: "demo", profile, rehearsal_only: true}, {id: "old-plant", profile},
  ];
  vi.spyOn(globalThis, "fetch").mockImplementation(async url =>
    response(String(url).endsWith("/config") ? {...config, profiles} : {...inspection, known_rehearsal: false}));
  render(<LineImport apiKey="test" onClose={vi.fn()} onImported={vi.fn()} onUnauthorized={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("传感器 CSV 内容"), {target: {value: "时间,二区温度\n2026-01-12 08:00,21"}});
  fireEvent.change(screen.getByLabelText("报警 CSV 内容"), {target: {value: "时间,报警码"}});
  fireEvent.click(screen.getByText("读取表头"));
  const low = await screen.findByLabelText("干燥二区温度下限");
  const high = screen.getByLabelText("干燥二区温度上限");
  expect(low).toHaveValue(null);
  expect(high).toHaveValue(null);
  expect(high).not.toBeRequired();
  fireEvent.change(low, {target: {value: "0"}});
  expect(high).toBeRequired();
  fireEvent.change(low, {target: {value: ""}});
  expect(high).not.toBeRequired();
  const select = screen.getByLabelText("复用已保存的映射");
  fireEvent.change(select, {target: {value: "demo"}});
  expect(screen.queryByRole("button", {name: /采用已核对的模板限值/})).not.toBeInTheDocument();
  fireEvent.change(select, {target: {value: "old-plant"}});
  expect(low).toHaveValue(null);
  fireEvent.click(screen.getByRole("button", {name: /采用已核对的模板限值 0–22/}));
  expect(low).toHaveValue(0);
  expect(high).toHaveValue(22);
});

it("keeps the engineer's point range when stepping back and rereading the same CSV", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url) =>
    response(String(url).endsWith("/config") ? config : inspection),
  );
  render(
    <LineImport
      apiKey="test"
      onClose={vi.fn()}
      onUnauthorized={vi.fn()}
      onImported={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("填入涂布线演练数据"));
  fireEvent.click(screen.getByText("读取表头"));
  const high = await screen.findByLabelText("干燥二区温度上限");
  fireEvent.change(high, { target: { value: "101.5" } });
  fireEvent.click(screen.getByText("上一步"));
  fireEvent.click(screen.getByText("读取表头"));
  expect(await screen.findByLabelText("干燥二区温度上限")).toHaveValue(101.5);
});

it("preserves a repair draft on a version conflict until the engineer chooses to load the newer revision", async () => {
  let latest = false;
  const record = {
    case_id: "pilot-qa",
    revision: 1,
    status: "confirmed",
    cause: "端子松动",
    ruled_out: "",
    action: "重新固定端子",
    verification: "两班复测正常",
    engineer: "甲",
    recorded: "2026-01-01T00:00:00Z",
    fault_mode_id: "",
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url, options) => {
    if (String(url).endsWith("/config")) return response(config);
    if (options?.method === "PUT") {
      latest = true;
      return response({ detail: "记录已被其他工程师更新" }, 409);
    }
    return response({ history: latest ? [record] : [], related: [] });
  });
  render(
    <RepairLog
      caseId="pilot-qa"
      title="工位异常"
      apiKey="test"
      writable={true}
      onSelect={vi.fn()}
      onClose={vi.fn()}
      onUnauthorized={vi.fn()}
    />,
  );
  const action = await screen.findByLabelText("处置经过");
  fireEvent.change(action, { target: { value: "我的草稿" } });
  fireEvent.change(screen.getByLabelText("恢复验证或待查事项"), {
    target: { value: "待复测" },
  });
  fireEvent.change(screen.getByLabelText("记录工程师"), {
    target: { value: "乙" },
  });
  fireEvent.click(screen.getByText("保存维修结果"));
  const reload = await screen.findByText("放弃草稿并读取最新记录");
  expect(action).toHaveValue("我的草稿");
  expect(screen.getByText("保存维修结果")).toBeDisabled();
  fireEvent.click(reload);
  expect(await screen.findByDisplayValue("重新固定端子")).toBeInTheDocument();
});

it("shows a read-only engineer classification and the origin of each related case", async () => {
  const record = {
    case_id: "pilot-qa", revision: 1, status: "confirmed", cause: "测温探头松动", action: "复查探头",
    verification: "复测稳定", engineer: "王工", fault_mode_id: "FM-001", recorded: "2026-01-01T00:00:00Z",
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url) =>
    response(String(url).endsWith("/config")
      ? { ...config, fault_modes: { "FM-001": "温控回路不稳定" } }
      : { source: "demo", origin: "rehearsal", history: [record],
          related: [{ ...record, case_id: "sample", origin: "registered", fault_mode_id: "" }] }),
  );
  render(<RepairLog caseId="pilot-qa" title="复查" apiKey="view" writable={false}
    onSelect={vi.fn()} onClose={vi.fn()} onUnauthorized={vi.fn()} />);
  expect(await screen.findByText("案例来源 · 演练导入")).toBeVisible();
  fireEvent.click(screen.getByText("第 1 版 · 王工 · 已确认"));
  expect(screen.getByText("FM-001 · 温控回路不稳定")).toBeVisible();
  expect(screen.getByText("注册样例")).toBeVisible();
  expect(screen.getByText("未选择故障模式")).toBeVisible();
  expect(screen.queryByRole("button", { name: "保存维修结果" })).toBeNull();
});

it("keeps non-overlapping edits and requires a decision for overlapping repair fields before saving", async () => {
  const original = {
    case_id: "pilot-qa", status: "unresolved", cause: "", ruled_out: "",
    action: "初检", verification: "待复核", engineer: "甲", fault_mode_id: "", revision: 1,
    recorded: "2026-01-01T00:00:00Z",
  };
  const latest = { ...original, action: "更换端子", ruled_out: "已排除风机", verification: "复测正常", revision: 2 };
  const saved: Record<string, unknown>[] = [];
  let failedRead = false;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url, options) => {
    if (String(url).endsWith("/config")) return response(config);
    if (String(url).includes("/repairs?")) return response({ items: [], total: 0 });
    if (options?.method === "PUT") {
      saved.push(JSON.parse(options.body as string));
      return saved.length === 1 ? response({detail:"请读取最新版本"}, 409)
        : response({ ...latest, ...saved[1], revision: 3 });
    }
    if (saved.length && !failedRead) {
      failedRead = true;
      return response({detail:"暂时无法读取"}, 503);
    }
    return response({ history: saved.length ? [latest, original] : [original], related: [] });
  });
  render(<RepairLog caseId="pilot-qa" title="工位异常" apiKey="test" writable
    onSelect={vi.fn()} onClose={vi.fn()} onUnauthorized={vi.fn()} />);
  const action = await screen.findByLabelText("处置经过");
  fireEvent.change(action, {target:{value:"重接探头"}});
  fireEvent.change(screen.getByLabelText("恢复验证或待查事项"), {target:{value:"当班复测"}});
  fireEvent.change(screen.getByLabelText("记录工程师"), {target:{value:"乙"}});
  fireEvent.click(screen.getByText("保存维修结果"));
  const compare = await screen.findByText("保留草稿并核对最新记录");
  fireEvent.click(compare);
  await screen.findByText(/暂时无法读取/);
  expect(action).toHaveValue("重接探头");
  fireEvent.click(compare);
  const actionConflict = await screen.findByRole("group", {name:"处置经过版本冲突"});
  const verificationConflict = screen.getByRole("group", {name:"恢复验证或待查事项版本冲突"});
  expect(screen.getByText("保存维修结果")).toBeDisabled();
  expect(screen.getByLabelText("已排除的原因")).toHaveValue("已排除风机");
  expect(screen.getByLabelText("记录工程师")).toHaveValue("乙");
  fireEvent.click(within(actionConflict).getByText("使用我的内容"));
  expect(screen.getByText("保存维修结果")).toBeDisabled();
  fireEvent.click(within(verificationConflict).getByText("使用已保存内容"));
  fireEvent.click(screen.getByText("保存维修结果"));
  await screen.findByText("已保存第 3 版维修记录");
  expect(saved[1]).toMatchObject({ expected_revision: 2, action:"重接探头", verification:"复测正常", engineer:"乙", ruled_out:"已排除风机" });
});
