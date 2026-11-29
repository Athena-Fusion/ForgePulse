import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CaseMeta, Diagnosis } from "./types";
import { AuthenticationRequired, downloadReport, fetchCases, fetchDiagnosis, type PilotAccess } from "./lib/api";
import { computeLineStatus } from "./lib/lineStatus";
import { Sidebar } from "./components/Sidebar";
import { Topbar } from "./components/Topbar";
import { DecisionBanner } from "./components/DecisionBanner";
import { ProcessMap } from "./components/ProcessMap";
import { EvidenceMap } from "./components/EvidenceMap";
import { Candidates } from "./components/Candidates";
import { Timeline } from "./components/Timeline";
import { EvidenceList } from "./components/EvidenceList";
import { PrimaryFinding } from "./components/PrimaryFinding";
import { DataQuality } from "./components/DataQuality";
import { DecisionLog } from "./components/DecisionLog";
import { ActionsPanel } from "./components/ActionsPanel";
import { ErrorBanner, DashboardSkeleton, EmptyState, Loading } from "./components/Feedback";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { SignalTrace } from "./components/SignalTrace";
import { ReferenceReview } from "./components/ReferenceRun";
import { MaterialReview } from "./components/MaterialReview";
import { MappingSnapshot } from "./components/MappingSnapshot";
import { LineImport } from "./components/LineImport";
import { RepairLog } from "./components/RepairLog";
import { HandoverEvidence } from "./components/HandoverEvidence";
import { FileSearch } from "lucide-react";

export default function App() {
  const [apiKey, setApiKey] = useState("");
  const [loginRequired, setLoginRequired] = useState(false);
  const onUnauthorized = useCallback(() => setLoginRequired(true), []);
  if (loginRequired) {
    return (
      <main className="access-panel">
        <h1>连接 ForgePulse</h1>
        <form onSubmit={(event) => {
          event.preventDefault();
          const key = String(new FormData(event.currentTarget).get("key") ?? "").trim();
          if (key) { setApiKey(key); setLoginRequired(false); }
        }}>
          <label htmlFor="access-key">工作台访问密钥</label>
          {apiKey && <p role="alert">密钥无效或已过期，请重新输入。</p>}
          <input id="access-key" name="key" type="password" required autoFocus />
          <button className="icon-command">连接工作台</button>
        </form>
      </main>
    );
  }
  return <Workspace apiKey={apiKey} onUnauthorized={onUnauthorized} />;
}

function Workspace({ apiKey, onUnauthorized }: { apiKey: string; onUnauthorized: () => void }) {
  const [cases, setCases] = useState<CaseMeta[]>([]);
  const [selectedCase, setSelectedCase] = useState("");
  const [diagnosis, setDiagnosis] = useState<Diagnosis | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [casesError, setCasesError] = useState<string | null>(null);

  const [pilotAccess,setPilotAccess]=useState<PilotAccess>("off");
  const [view,setView]=useState<"diagnosis"|"import"|"repair">("diagnosis");
  const [casesLoading, setCasesLoading] = useState(true);
  const [listAttempt, setListAttempt] = useState(0);
  const [diagnosisAttempt, setDiagnosisAttempt] = useState(0);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const reportRequest = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function loadCases() {
      setCasesLoading(true);
      setCasesError(null);
      try {
        const {cases:data,pilotAccess:access} = await fetchCases({ apiKey, signal: controller.signal });
        if (controller.signal.aborted) return;
        setCases(data);
        setPilotAccess(access);
        if (data.length > 0) {
          const requestedCase = new URLSearchParams(window.location.search).get("case");
          const initialCase = data.some((item) => item.case_id === requestedCase)
            ? requestedCase!
            : data[0].case_id;
          setSelectedCase((current) => current || initialCase);
        }
      } catch (reason) {
        if (controller.signal.aborted) return;
        if (reason instanceof AuthenticationRequired) onUnauthorized();
        else setCasesError(reason instanceof Error ? reason.message : "案例列表加载失败");
      } finally {
        if (!controller.signal.aborted) setCasesLoading(false);
      }
    }
    void loadCases();
    return () => controller.abort();
  }, [apiKey, listAttempt, onUnauthorized]);

  useEffect(() => {
    if (!selectedCase) return;
    const controller = new AbortController();
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const result = await fetchDiagnosis(selectedCase, { apiKey, signal: controller.signal });
        if (!controller.signal.aborted) setDiagnosis(result);
      } catch (reason) {
        if (controller.signal.aborted) return;
        setDiagnosis(null);
        if (reason instanceof AuthenticationRequired) onUnauthorized();
        else setError(reason instanceof Error ? reason.message : "诊断失败");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [selectedCase, diagnosisAttempt, apiKey, onUnauthorized]);

  useEffect(() => () => reportRequest.current?.abort(), []);

  async function exportReport() {
    reportRequest.current?.abort();
    const controller = new AbortController();
    reportRequest.current = controller;
    setExporting(true);
    setExportError(null);
    try {
      await downloadReport(selectedCase, { apiKey, signal: controller.signal });
    } catch (reason) {
      if (controller.signal.aborted) return;
      if (reason instanceof AuthenticationRequired) onUnauthorized();
      else setExportError(reason instanceof Error ? reason.message : "报告导出失败");
    } finally {
      if (!controller.signal.aborted) setExporting(false);
    }
  }

  const selectedMeta = useMemo(
    () => cases.find((item) => item.case_id === selectedCase),
    [cases, selectedCase],
  );

  const selectCase = useCallback((caseId: string) => {
    setView("diagnosis");
    if (caseId === selectedCase) return;
    reportRequest.current?.abort();
    setExportError(null);
    setExporting(false);
    setLoading(true);
    setError(null);
    setSelectedCase(caseId);
    const url = new URL(window.location.href);
    url.searchParams.set("case", caseId);
    if (url.hash === "#case-work-order") url.hash = "";
    window.history.replaceState({}, "", url);
  }, [selectedCase]);

  const switching = !!diagnosis && selectedCase !== diagnosis.case_id;
  const displayedMeta = switching ? cases.find(item => item.case_id === diagnosis.case_id) : selectedMeta;

  return (
    <main className="workspace">
      <Sidebar
        cases={cases}
        listPending={casesLoading || !!casesError}
        selectedCase={selectedCase}
        onSelectCase={selectCase}
        displayedCase={diagnosis?.case_id ?? selectedCase}
        onImport={pilotAccess === "write" ? () => setView("import") : undefined}
      />

      <section className="content">
        {view==="import" ? <LineImport apiKey={apiKey} onClose={()=>setView("diagnosis")} onUnauthorized={onUnauthorized}
          onImported={id=>{setDiagnosis(null);selectCase(id);setListAttempt(n=>n+1);}}/> :
         view==="repair" ? <RepairLog key={selectedCase} caseId={selectedCase} title={selectedMeta?.title_zh||selectedMeta?.title||selectedCase}
           apiKey={apiKey} writable={pilotAccess==="write"} onSelect={selectCase} onClose={()=>setView("diagnosis")} onUnauthorized={onUnauthorized}/> :
         <>
        <Topbar
          meta={displayedMeta}
          pendingCaseTitle={switching ? selectedMeta?.title_zh || selectedMeta?.title || "所选案例" : undefined}
          onRepair={pilotAccess !== "off" && selectedCase ? () => setView("repair") : undefined}
          loading={loading}
          canRefresh={!!selectedCase}
          onRefresh={() => setDiagnosisAttempt(n => n + 1)}
          canExport={!!diagnosis && !loading}
          exporting={exporting}
          onExport={exportReport}
        />

        {casesError && (
          <ErrorBanner message={casesError} onRetry={() => setListAttempt(n => n + 1)} />
        )}

        {error && (
          <ErrorBanner message={error} onRetry={() => setDiagnosisAttempt(n => n + 1)} />
        )}

        {exportError && <ErrorBanner message={exportError} onRetry={exportReport} />}
        {casesLoading && !cases.length && <Loading label="正在加载案例列表" />}
        {loading && !diagnosis && <DashboardSkeleton />}

        {!casesLoading && !loading && !selectedCase && !casesError && (
          <EmptyState
            icon={<FileSearch size={28} />}
            title="暂无可分析的案例"
            hint="导入产线案例后即可查看诊断。"
          />
        )}

        {switching && <p className="sr-only" role="status">正在打开{selectedMeta?.title_zh || selectedMeta?.title || "所选案例"}</p>}
        {diagnosis && (
          <div inert={switching} aria-busy={switching} className="case-result">
            <ErrorBoundary key={diagnosis.case_id}>
              <CaseDashboard diagnosis={diagnosis} apiKey={apiKey} onUnauthorized={onUnauthorized} />
            </ErrorBoundary>
          </div>
        )}
        </>}
      </section>
    </main>
  );
}

function CaseDashboard({ diagnosis, apiKey, onUnauthorized }: {
  diagnosis: Diagnosis;
  apiKey: string;
  onUnauthorized: () => void;
}) {
  const [openEvidence, setOpenEvidence] = useState<Set<string>>(new Set());
  const [focusedEvidence, setFocusedEvidence] = useState<string | null>(null);
  const localizedSummary = useMemo(() => {
    if (diagnosis.diagnosis_status === "insufficient_evidence") {
      return `现有证据不足以确认根因，需先补采关键数据。`;
    }
    if (diagnosis.diagnosis_status === "conflicting_evidence") {
      return `报警与传感器证据不一致，维修前必须先核验仪表与时间对齐。`;
    }
    const primary = diagnosis.primary_root_cause?.title_zh ?? diagnosis.primary_root_cause?.title;
    return diagnosis.diagnosis_status === "provisional"
      ? `初步判断为${primary ?? "原因待查"}，仍需核验。`
      : `当前主根因：${primary ?? "尚未确定"}。`;
  }, [diagnosis]);

  const focusEvidence = useCallback((evidenceId: string) => {
    setFocusedEvidence(evidenceId);
    setOpenEvidence((current) => new Set(current).add(evidenceId));
    const target = document.getElementById(`evidence-${evidenceId}`);
    target?.querySelector("button")?.focus({ preventScroll: true });
    target?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "start" });
  }, []);

  const toggleEvidence = useCallback((id: string) => {
    setOpenEvidence((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const stations = useMemo(() => computeLineStatus(diagnosis), [diagnosis]);

  return (
    <div className="dashboard-body">
      <div className="dashboard-row-top">
        <DecisionBanner
          diagnosis={diagnosis}
          summary={localizedSummary}
        />
        <ProcessMap stations={stations} />
      </div>

      {diagnosis.mapping_profile && <SignalTrace key={diagnosis.case_id} caseId={diagnosis.case_id} apiKey={apiKey}
        profile={diagnosis.mapping_profile} evidence={diagnosis.evidence} onUnauthorized={onUnauthorized}/>}
      <div className="dashboard-grid-columns">
        <div className="dashboard-column">
          <EvidenceMap diagnosis={diagnosis} onFocus={focusEvidence} />
          <HandoverEvidence diagnosis={diagnosis} onFocus={focusEvidence}/>
          <Candidates diagnosis={diagnosis} onFocus={focusEvidence} />
          <Timeline diagnosis={diagnosis} onFocus={focusEvidence} />
          <EvidenceList
            diagnosis={diagnosis}
            openSet={openEvidence}
            focused={focusedEvidence}
            onToggle={toggleEvidence}
          />
        </div>

        <div className="dashboard-column">
          <PrimaryFinding diagnosis={diagnosis} />
          <DataQuality diagnosis={diagnosis} />
          {diagnosis.reference_comparison && <ReferenceReview comparison={diagnosis.reference_comparison} offset={diagnosis.mapping_profile?.utc_offset ?? "+00:00"}/>}
          {diagnosis.mapping_profile && <MaterialReview key={"roll-" + diagnosis.case_id} trace={diagnosis.material_trace} offset={diagnosis.mapping_profile.utc_offset}/> }
          {diagnosis.mapping_profile && <MappingSnapshot key={diagnosis.case_id} profile={diagnosis.mapping_profile} apiKey={apiKey} caseId={diagnosis.case_id} onUnauthorized={onUnauthorized}/>}
          <ActionsPanel diagnosis={diagnosis} />
          <DecisionLog diagnosis={diagnosis} />
        </div>
      </div>
    </div>
  );
}
