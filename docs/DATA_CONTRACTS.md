# Data Contracts

ForgePulse 的数据必须先结构化，再交给 Agent 推理。

## Case Manifest

位置：

```text
data/samples/<case_id>/case_manifest.json
```

关键字段：

- `case_id`
- `title`
- `industry`
- `line`
- `station`
- `incident_window`
- `files`
- `expected_outputs`

诊断仅统计事故时间窗内的报警和传感器读数，包含起止时刻。时区写法应与事件窗口一致，带偏移量的时间按实际时刻排序。关键传感器在窗口内没有有效读数时，诊断会标记证据缺失。

## Sensor CSV

必需列：

- `timestamp`
- `dryer_zone_1_temp_c`
- `dryer_zone_2_temp_c`
- `web_tension_n`
- `line_speed_m_min`
- `fan_frequency_hz`
- `drive_current_a`
- `thickness_um`

现场导入按映射模板选择实际具备的点位，至少选一项。还可单独映射涂层面密度 `coat_weight_g_m2`（标准单位 g/m²，1 mg/cm² = 10 g/m²）和卷材边缘位置 `web_edge_position_mm`（标准单位 mm）。这两项没有内置配方限值。横向偏差百分比、包含基材的总面密度、张力剖面斜率各有不同物理含义，映射时须核对源数据定义。

## Alarm CSV

报警原件可以暂时缺席。请求省略 `alarm_csv` 和 `alarm_file` 时，导入结果会明确写入 `alarm_source_available: false`，报警事件数为 `null`，诊断会跳过报警关联并把现场日志核对列为缺失证据。带有表头但窗口内没有事件的报警 CSV 仍表示原件已提供，事件数为 `0`，两种情况不会合并。

必需列：

- `timestamp`
- `alarm_code`
- `severity`
- `message`
- `status`

## Evidence Object

```json
{
  "id": "EV-001",
  "source": "sensor_csv",
  "timestamp": "2026-06-10T10:18:00+08:00",
  "summary": "dryer_zone_2_temp_c rose above upper control band",
  "value": "96.8 C",
  "field": "dryer_zone_2_temp_c"
}
```

## Diagnosis Object

```json
{
  "candidate_id": "RC-001",
  "title": "Dryer zone 2 temperature control loop instability",
  "confidence": 0.78,
  "evidence_match_score": 78,
  "priority": "high",
  "evidence_ids": ["EV-001", "EV-004"],
  "recommended_actions": ["Check temperature controller output", "Inspect heater relay and sensor wiring"]
}
```


`evidence_match_score` is the rule-based score out of 100, after role and evidence-sufficiency caps. The legacy `confidence` field retains its normalized value for existing clients. The five scoring components remain available in `score_breakdown`. Field accuracy requires separate validation against engineer-confirmed incidents.

Imported cases carry their applied `mapping_profile`. An alarm or sensor evidence item includes `source_ref` for tracing its normalized value to the original CSV. The pilot API retains the source payload at `GET /pilot/cases/{case_id}/source` and revision history at `GET /pilot/cases/{case_id}/repairs`. Submitting a repair requires the latest `expected_revision`, starting at zero. A stale edit returns HTTP 409.

New repair revisions include `diagnosis_at_save` with the rule engine version, diagnosis status, leading candidate (or null), and the SHA-256 of the saved Markdown report. Readers can retrieve those exact UTF-8 bytes from `GET /pilot/cases/{case_id}/repairs/{revision}/report`. Older revisions without a snapshot return 404 for that endpoint. The current diagnosis and its export remain available separately.

### 分列的传感器采样时间

采样时间可使用单列 `sensor_time`，也可在映射中同时指定 `sensor_date`、`sensor_date_order`（`YMD`、`MDY` 或 `DMY`）和 `sensor_time`。分列日期使用四位年份，例如显式指定 `MDY` 时，`07/29/2020` 表示 2020 年 7 月 29 日。时刻可以是 `12:00:00` 或 Excel 当日小数 `0.5`。时区取该线映射的 UTC 偏移，原始证据保留日期和时刻两格的值。同配方参考段使用相同的列名和日期顺序。

工程师可用 `POST /pilot/sample-window` 解析文件首末两条采样。提交 `sensor_date_order`、`first` 和 `last`，每条采样包含原始字符串 `date` 和 `time`。响应的 `start`、`end` 为按先后排序的本地 ISO 时刻，供工程师核对事故窗口。

## 同工位卷料台账

导入 JSON 可附 `material_ledger`，包含文件名 `file` 与 CSV 文本 `csv`。CSV 必需表头为卷号（`roll_id`）、上卷时间（`start`）、下卷时间（`end`）。可选批次（`batch_id`）、产线（`line`）、工位（`station`）。多工位混合导出应保留标识列，单一工位台账沿用导入映射。单次支持 5,000 条台账记录。

上下卷按左闭右开区间处理；事故采样包含结束时刻。如果下一卷恰在末次采样时上卷，该卷会列为仅交界时刻的匹配项。无时区时间使用现场映射的 UTC 偏移。预览、诊断和导出报告均提供卷号、批次、原始行以及空档和重叠区间。缺台账、台账与时间窗无交集、末次采样未对应卷号分别呈现。卷料交集只用于确定同工位待核查的物料，故障匹配分独立计算。

### 配方限值

每个点位的 `low` 和 `high` 必须同时填写，或同时留空。留空点位继续保留原始读数和连续趋势，系统不会把它的趋势升级为越限证据或根因候选。诊断和报告会列出待工程师确认的点位。导入保存的映射快照决定本案使用的限值，后续修改模板不会改写历史案例。

传感器证据的 `limit_assessment` 取值为 `exceeded`、`within_limits` 或 `no_limits`。连续变化全程处于配方带内时，时间线保留变化方向和实测值。越限判据使用严格越过上下限的读数，跨点位越限重叠按相同采样时刻统计。
