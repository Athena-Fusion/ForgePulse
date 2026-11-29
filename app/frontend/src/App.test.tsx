import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import App from "./App";
import { makeCase, makeDiagnosis } from "./__fixtures__/diagnosis";

function jsonOk(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
}

describe("App", () => {
  beforeEach(() => {
    // Dev mode (non-prod) without VITE_STATIC_API → calls localhost:8000.
    vi.stubEnv("VITE_STATIC_API", "");
  });
  afterEach(() => {
    window.history.replaceState({}, "", "/");
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it("shows a retryable error banner when case loading fails", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValueOnce(new Error("network down"))
      .mockResolvedValueOnce(jsonOk([makeCase()]))
      .mockResolvedValueOnce(jsonOk(makeDiagnosis()));

    render(<App />);
    expect(await screen.findByText(/案例列表加载失败|network down/)).toBeInTheDocument();

    // Retry triggers the second fetch (success).
    fireEvent.click(screen.getByText("重试"));
    await screen.findByRole("heading", { name: "根因与证据" });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("renders the dashboard after a successful load", async () => {
    const diag = makeDiagnosis();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/cases")) return jsonOk([makeCase()]);
      if (url.includes("/diagnosis")) return jsonOk(diag);
      return new Response("not found", { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "根因与证据" })).toBeInTheDocument();
    });
    expect(screen.getAllByText("干燥二区温控偏差").length).toBeGreaterThan(0);
  });

  it("renders the process map with a critical station driven by evidence", async () => {
    const diag = makeDiagnosis();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/cases")) return jsonOk([makeCase()]);
      if (url.includes("/diagnosis")) return jsonOk(diag);
      return new Response("not found", { status: 404 });
    });

    render(<App />);
    await waitFor(() => {
      // EV-1 value DRY-122 → dryer2 critical label "温控偏差"
      expect(screen.getByText("温控偏差")).toBeInTheDocument();
    });
  });

  it("commits the case title, actions and evidence together after a slow switch", async () => {
    let finish!: (value: Response) => void;
    const next = new Promise<Response>(resolve => { finish = resolve; });
    const cases = [makeCase({ title_zh: "原案例" }), makeCase({ case_id: "CASE-002", title_zh: "新案例" })];
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(jsonOk(cases))
      .mockResolvedValueOnce(jsonOk(makeDiagnosis())).mockReturnValueOnce(next);
    render(<App />);
    await screen.findByRole("heading", { name: "根因与证据" });
    const selected = screen.getByRole("button", { name: /新案例/ });
    selected.focus();
    fireEvent.click(selected);
    expect(selected).toHaveFocus();
    expect(screen.getByRole("heading", { name: "原案例" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "导出报告" })).toBeDisabled();
    expect(screen.getByText("正在打开新案例")).toBeInTheDocument();
    expect(document.querySelector(".case-result")).toHaveAttribute("inert");
    expect(document.querySelector(".skeleton")).toBeNull();
    await act(async () => finish(jsonOk(makeDiagnosis({ case_id: "CASE-002", diagnosis_status: "conflicting_evidence" }))));
    expect(screen.getByRole("heading", { name: "新案例" })).toBeInTheDocument();
    expect(selected).toHaveAttribute("aria-current", "page");
    expect(selected).toHaveFocus();
    expect(screen.getByRole("button", { name: "导出报告" })).toBeEnabled();
    expect(document.querySelector(".case-result")).not.toHaveAttribute("inert");
  });

  it("discards the previous case's late response", async () => {
    let finishFirst!: (response: Response) => void;
    const pending = new Promise<Response>(resolve => { finishFirst = resolve; });
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonOk([makeCase(), makeCase({ case_id: "CASE-002", title_zh: "第二案例" })]))
      .mockReturnValueOnce(pending)
      .mockResolvedValueOnce(jsonOk(makeDiagnosis({ case_id: "CASE-002", diagnosis_status: "conflicting_evidence" })));
    render(<App />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: /第二案例/ }));
    await screen.findByText(/报警与传感器证据不一致/);
    await act(async () => { finishFirst(jsonOk(makeDiagnosis())); });
    expect(screen.getByText(/报警与传感器证据不一致/)).toBeInTheDocument();
    expect(fetchMock.mock.calls[1][1]?.signal?.aborted).toBe(true);
  });

  it("authenticates and exports the report with the request header", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(jsonOk([makeCase()]))
      .mockResolvedValueOnce(jsonOk(makeDiagnosis()))
      .mockResolvedValueOnce(new Response(null, { status: 429 }));
    render(<App />);
    fireEvent.change(await screen.findByLabelText("工作台访问密钥"), { target: { value: "test-access" } });
    fireEvent.click(screen.getByRole("button", { name: "连接工作台" }));
    await screen.findByRole("heading", { name: "根因与证据" });
    fireEvent.click(screen.getByRole("button", { name: "导出报告" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("报告导出失败");
    const [url, config] = fetchMock.mock.calls[3];
    expect(String(url)).toMatch(/\/cases\/CASE-001\/report$/);
    expect(config?.headers).toMatchObject({ "X-API-Key": "test-access" });
  });
});
