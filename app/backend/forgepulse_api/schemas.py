from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, computed_field


from .services.reference_run import ReferenceComparison


DiagnosisStatus = Literal[
    "confirmed",
    "provisional",
    "insufficient_evidence",
    "conflicting_evidence",
]
DiagnosticRole = Literal[
    "equipment_cause",
    "coupled_secondary_factor",
    "quality_effect",
]


class Evidence(BaseModel):
    id: str
    source: str
    source_ref: str | None = None
    alarm_status: str | None = None
    limit_assessment: Literal["within_limits", "exceeded", "no_limits"] | None = None
    summary: str
    timestamp: str | None = None
    field: str | None = None
    value: str | None = None


class TimelineEvent(BaseModel):
    timestamp: str
    title: str
    detail: str
    severity: Literal["info", "warning", "major", "critical"] = "info"
    evidence_ids: list[str] = Field(default_factory=list)


class ScoreBreakdown(BaseModel):
    alarm_match: float = 0.0
    sensor_correlation: float = 0.0
    sop_match: float = 0.0
    maintenance_similarity: float = 0.0
    operator_note_match: float = 0.0
    total: float = 0.0


class RootCauseCandidate(BaseModel):
    candidate_id: str
    title: str
    title_zh: str | None = None
    confidence: float
    priority: Literal["low", "medium", "high"]
    evidence_ids: list[str]
    rationale: str
    score_breakdown: ScoreBreakdown | None = None
    fault_mode_id: str | None = None
    diagnostic_role: DiagnosticRole = "equipment_cause"
    why_ranked: str = ""
    missing_evidence: list[str] = Field(default_factory=list)


    @computed_field
    @property
    def evidence_match_score(self) -> float:
        """Rule-based points after role and evidence-sufficiency caps, out of 100."""
        return round(self.confidence * 100, 1)


class RecommendedAction(BaseModel):
    action_id: str
    title: str
    type: str
    linked_candidate_ids: list[str]
    detail: str
    role: str | None = None


class WorkOrderDraft(BaseModel):
    title: str
    priority: str
    assignee_role: str
    tasks: list[str]
    safety_notes: list[str]


class ProcessStep(BaseModel):
    step: str
    status: Literal["completed", "skipped", "error"]
    detail: str
    duration_ms: float | None = None


class DataQualityReport(BaseModel):
    sensor_rows: int
    sensor_value_counts: dict[str, int] = Field(default_factory=dict)
    alarm_events: int | None
    alarm_source_available: bool = True
    sop_sections: int
    maintenance_records: int
    missing_fields: list[str]
    warnings: list[str]
    invalid_fields: list[str] = Field(default_factory=list)
    completeness_score: float = 1.0


class EvidenceLink(BaseModel):
    source_id: str
    target_id: str
    relation: str


class ValueEstimate(BaseModel):
    metric: str
    baseline: str
    projected: str
    assumption: str
    configured: bool = False


class AgentDecision(BaseModel):
    state: str
    decision: str
    reason: str


class CandidateNote(BaseModel):
    """LLM review note for a single root-cause candidate (advisory only)."""

    candidate_id: str
    rationale_refined: str = ""
    why_ranked_refined: str = ""


class AgentReasoning(BaseModel):
    """Advisory LLM review layer.

    Produced by the model provider after the deterministic engine has finalized
    the structured diagnosis. It never overrides structured fields (status,
    candidates, confidence, scores, actions); it only contributes natural
    language review, uncertainty flags, and safety reaffirmation. Every
    referenced evidence id must belong to the diagnosis evidence set.
    """

    mode: str
    review_summary: str
    candidate_notes: list[CandidateNote] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    safety_reaffirmation: str = ""
    referenced_evidence_ids: list[str] = Field(default_factory=list)
    warning: str | None = None


class MaterialWindow(BaseModel):
    start: str
    end: str


class RollMatch(MaterialWindow):
    roll_id: str
    batch: str
    row: int
    original_start: str
    original_end: str


class MaterialTrace(BaseModel):
    file: str
    line: str
    station: str
    window: MaterialWindow
    total_rows: int
    station_rows: int
    matches: list[RollMatch]
    gaps: list[MaterialWindow]
    overlaps: list[MaterialWindow]
    end_record_count: int


class Diagnosis(BaseModel):
    reference_comparison: ReferenceComparison | None = None
    material_trace: MaterialTrace | None = None
    mapping_profile: dict | None = None
    case_id: str
    diagnosis_status: DiagnosisStatus = "provisional"
    incident_summary: str
    timeline: list[TimelineEvent]
    evidence: list[Evidence]
    root_cause_candidates: list[RootCauseCandidate]
    primary_root_cause: RootCauseCandidate | None = None
    contributing_factors: list[RootCauseCandidate] = Field(default_factory=list)
    downstream_effects: list[RootCauseCandidate] = Field(default_factory=list)
    business_risks: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    recommended_actions: list[RecommendedAction]
    work_order_draft: WorkOrderDraft
    postmortem_summary: str
    limitations: list[str]
    diagnostic_process: list[ProcessStep] = Field(default_factory=list)
    agent_decisions: list[AgentDecision] = Field(default_factory=list)
    evidence_links: list[EvidenceLink] = Field(default_factory=list)
    data_quality: DataQualityReport | None = None
    value_estimates: list[ValueEstimate] = Field(default_factory=list)
    agent_reasoning: AgentReasoning | None = None
