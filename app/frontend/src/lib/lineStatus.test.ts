import { describe, it, expect } from "vitest";
import { computeLineStatus } from "./lineStatus";
import type { Diagnosis } from "../types";
import { emptyProfile } from "./pilot";

function diagWith(evidence: { id: string; source: string; field?: string; value?: string; alarm_status?: string }[], status: Diagnosis["diagnosis_status"] = "confirmed"): Diagnosis {
  return {
    case_id: "t",
    diagnosis_status: status,
    incident_summary: "",
    timeline: [],
    evidence: evidence as Diagnosis["evidence"],
    root_cause_candidates: [],
    contributing_factors: [],
    downstream_effects: [],
    business_risks: [],
    missing_evidence: [],
    conflicting_evidence: [],
    recommended_actions: [],
    work_order_draft: { title: "", priority: "", assignee_role: "", tasks: [], safety_notes: [] },
    postmortem_summary: "",
    limitations: [],
    diagnostic_process: [],
    agent_decisions: [],
    evidence_links: [],
    value_estimates: [],
  };
}

describe("computeLineStatus", () => {
  it("leaves observation-only and unmapped stations unassessed while retaining an independent alarm", () => {
    const d = diagWith([
      {id:"V1",source:"sensor",field:"web_tension_n"}, {id:"A1",source:"alarm",value:"DRY-122"},
    ]);
    d.mapping_profile = emptyProfile();
    d.mapping_profile.points.web_tension_n = {column:"张力", unit:"N", critical:false};
    const stations = computeLineStatus(d);
    expect(stations.tension.status).toBe("unknown");
    expect(stations.coater.status).toBe("unknown");
    expect(stations.dryer2.status).toBe("critical");
  });
  it("returns unassessed stations when diagnosis is null", () => {
    const stations = computeLineStatus(null);
    expect(stations.dryer2.status).toBe("unknown");
    expect(stations.tension.status).toBe("unknown");
    expect(Object.keys(stations)).toHaveLength(6);
  });

  it("marks coater warning on thickness field", () => {
    const stations = computeLineStatus(diagWith([{ id: "EV1", source: "sensor", field: "thickness_um" }]));
    expect(stations.coater.status).toBe("warning");
    expect(stations.dryer2.status).toBe("unknown");
  });

  it("marks tension critical on drive current field", () => {
    const stations = computeLineStatus(diagWith([{ id: "EV1", source: "sensor", field: "drive_current_a" }]));
    expect(stations.tension.status).toBe("critical");
  });

  it("marks dryer2 critical on alarm DRY-122", () => {
    const stations = computeLineStatus(diagWith([{ id: "EV1", source: "alarm", value: "DRY-122" }]));
    expect(stations.dryer2.status).toBe("critical");
  });

  it("downgrades dryer2 to warning when evidence is conflicting", () => {
    const stations = computeLineStatus(
      diagWith([{ id: "EV1", source: "alarm", value: "DRY-122" }], "conflicting_evidence"),
    );
    expect(stations.dryer2.status).toBe("warning");
  });

  it("is rule-driven: alarm TEN-204 hits tension, not coater", () => {
    const stations = computeLineStatus(diagWith([{ id: "EV1", source: "alarm", value: "TEN-204" }]));
    expect(stations.tension.status).toBe("critical");
    expect(stations.coater.status).toBe("unknown");
  });
  it("does not attribute cleared alarms or unrelated values to the station", () => {
    const d = diagWith([
      {id:"A1", source:"现场报警", value:"DRY-122", alarm_status:"recovered"},
      {id:"A2", source:"alarms.csv", value:"AIR-305"},
      {id:"M1", source:"维修历史", value:"DRY-122"},
    ]);
    d.timeline.push({timestamp:"t", title:"Alarm AIR-305", detail:"warning (status: 已解除)", severity:"warning", evidence_ids:["A2"]});
    expect(computeLineStatus(d).dryer2.status).toBe("unknown");
    d.evidence.push({id:"A3", source:"现场报警", value:"AIR-305", alarm_status:"active", summary:"风机报警"});
    expect(computeLineStatus(d).dryer2).toMatchObject({status:"critical", abnormalLabel:"风机异常"});
  });
  it("distinguishes a gap from a fully sampled station and retains measured excursions", () => {
    const d = diagWith([]);
    d.data_quality = {
      sensor_rows: 3, sensor_value_counts: {thickness_um: 2, dryer_zone_1_temp_c: 3},
      alarm_events: 0, sop_sections: 0, maintenance_records: 0, missing_fields: [],
      warnings: [], invalid_fields: [], completeness_score: 0.5,
    };
    expect(computeLineStatus(d).coater.status).toBe("unknown");
    expect(computeLineStatus(d).dryer1.status).toBe("normal");
    d.evidence.push({id:"S0", source:"sensor", field:"dryer_zone_1_temp_c", summary:"限值内上升", limit_assessment:"within_limits"});
    expect(computeLineStatus(d).dryer1.status).toBe("normal");
    d.evidence.push({id:"S1", source:"sensor", field:"thickness_um", summary:"超限", limit_assessment:"exceeded"});
    expect(computeLineStatus(d).coater.status).toBe("warning");
  });
});
