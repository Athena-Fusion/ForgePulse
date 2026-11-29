import { describe, it, expect } from "vitest";
import {
  translateEvidenceIssue,
  translateRankingSummary,
  evidenceSourceLabel,
  lineLabel,
  stationLabel,
  STATUS_LABEL,
  DECISION_LABEL,
} from "./labels";

describe("labels", () => {
  it("translates known evidence issue prefixes to Chinese", () => {
    expect(translateEvidenceIssue("primary alarm: DRY-122")).toBe("主报警证据： DRY-122");
    expect(translateEvidenceIssue("critical sensor field: fan_frequency_hz")).toBe(
      "关键传感器字段： 风机频率",
    );
  });

  it("translates the alarm-vs-sensor conflict sentence", () => {
    expect(
      translateEvidenceIssue("alarms favor dryer, while sensor anomalies favor tension"),
    ).toBe("报警证据支持 dryer，但传感器异常支持 tension");
  });

  it("maps every diagnosis status to a Chinese label", () => {
    expect(STATUS_LABEL.confirmed).toBe("证据充分");
    expect(STATUS_LABEL.conflicting_evidence).toBe("证据冲突");
  });

  it("maps decision codes", () => {
    expect(DECISION_LABEL.continue_with_caution).toBe("谨慎继续");
    expect(DECISION_LABEL.conflicting_evidence).toContain("核验冲突");
  });

  it("keeps visible diagnosis language in Chinese while retaining raw source identity", () => {
    expect(evidenceSourceLabel("sensor_readings.csv")).toBe("传感器采样");
    expect(lineLabel("cell coating line A")).toBe("涂布线 A");
    expect(stationLabel("dryer section and web tension control")).toBe("干燥段与张力控制");
    expect(stationLabel("dryer section airflow and temperature control")).toBe("干燥段风量与温控");
    expect(stationLabel("自定义工位")).toBe("自定义工位");
    expect(
      translateRankingSummary("Ranked from alarm 100%, sensor 100%, SOP 100%, maintenance 50%, and operator note 13% evidence."),
    ).toBe("报警 100% · 传感器 100% · SOP 100% · 维修记录 50% · 交班记录 13%");
  });
});
