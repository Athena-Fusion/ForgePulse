# Pilot Deployment Plan

ForgePulse 的市场化目标是先成为 **厂内试点级诊断助手**，而不是直接进入生产控制闭环。

## 启动与验收

本版本支持一条涂布线的历史事故回放。输入来自现场导出的 CSV。工位工程师负责确认配方上下限，另请一位工程师在查看维修记录前独立复核诊断。

从仓库根目录运行。首次安装依赖和构建需要软件包来源；启动后的导入、诊断、维修回填在本机执行。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e './app/backend[dev]'
(cd app/frontend && npm ci && VITE_LIVE_API=true npm run build)
export FORGEPULSE_MODEL_PROVIDER=offline
export FORGEPULSE_STATIC_DIR="$PWD/app/frontend/dist"
export FORGEPULSE_PILOT_DB="$PWD/.runtime/pilot/forgepulse.sqlite3"
# 单机演练，监听回环地址。
export FORGEPULSE_PILOT_LOCAL_WRITE=1
.venv/bin/python -m uvicorn forgepulse_api.main:app --host 127.0.0.1 --port 7860
```

打开本机 7860 端口，点“导入产线数据”。首次可选“填入涂布线演练数据”。内置演练归入演示来源，在映射页还可选“填入演练参考段”。其他历史导入在盲评前应由负责人核实来源。在厂内共享服务上，取消 `FORGEPULSE_PILOT_LOCAL_WRITE`，设置 `FORGEPULSE_API_KEYS`，为每位工程师分配独立的 engineer 密钥，为评审分配 viewer 密钥。通过厂内 HTTPS 入口访问，并将 SQLite 路径指向持久卷。所有有权读取的成员均可查看该库的原始文件，一个试点组使用一个库。备份请使用 SQLite 的 backup 接口，例如 `sqlite3 "$FORGEPULSE_PILOT_DB" ".backup '/private/backup/pilot.sqlite3'"`，在另一目录打开副本核对案例与维修版本。

| 环节 | 现场操作 | 核对依据 |
|---|---|---|
| 导入映射 | 选择逗号分隔的传感器、报警 CSV（UTF-8 或 GB18030），选择时间列、点位、原单位、关键点位及配方上下限。为现场报警码填写别名。报警原件暂未取得时可勾选缺失并先导入传感器。 | 预览显示事故时间窗内采样和报警数、报警原件是否提供、未知报警码、换算抽样与缺失点位。已解除、已恢复等报警保留在时间线，单独的恢复事件不会给故障加分。报警原件缺失与空报警文件分开显示，诊断会跳过报警关联并要求用现场日志补核。上下限按界面显示的标准单位填写。留空上下限的点位只展示实测趋势。带偏移的时间采用自身时区；无偏移采用映射中的 UTC 偏移。 |
| 诊断与取证 | 查看候选、展开“匹配分如何计算”，点击证据编号并打开原始位置。可从“本次导入映射”下载原始文本与快照。 | 核对原始文件、行号、列名、数值与单位。匹配分按规则衡量证据支持程度；缺失或冲突时显示受限分数。命中率需用独立事故统计。 |
| 采样趋势与报警 | 在导入案例选择温度和张力，逐条查看报警发生及恢复时刻。 | 两条曲线使用各自的单位和配方上下限，缺失读数保留。未提供报警原件时页面显示未知状态并隐藏报警图例。长于正常节拍的采样断档会断开曲线，避免把跨停机空档连成漂移。对照原始 CSV 行核实。 |
| 历史参考段 | 在映射页可附一份同线、同工位、同配方、早于事故的稳定段或正常换卷 CSV，由工程师确认来源和单位。 | 对照两段样本的范围、中位数、缺测数及超出参考范围的事故读数。此历史范围不参与工艺限值或根因分计算。 |
| 卷料复核 | 需要核对物料时，在导入第一步附上同工位上下卷台账，预览匹配卷并核对换卷交界。 | 核对卷号、批次、来源文件和行号。台账空档、多条记录重叠或缺少末时刻记录时，由质量人员复核。 |
| 中文交班 | 填入交班原文，例如“换卷后张力波动，风机未见异常，怀疑辊面污染，清辊后恢复”。 | 区分实际异常、否定、待核验、恢复与操作记录。仅明确描述的异常可支持相关故障。需同时有报警或传感器依据才能进入候选。 |
| 维修回填 | 在“维修记录与相似案例”记录状态、实际原因、排除项、处置、验证结果与记录人。允许填写库外根因。 | 保存后刷新、导出报告，核对版本。用第二宗同工位或同故障模式事故打开相似案例，核对引用原因与来源。改回待查后该记录退出推荐。 |

跨案例查找处置经验时，在“维修记录与相似案例”中打开维修记录库，可组合选择来源、状态、产线、工位及关键词，再回到原案例核查历史版本。

现场每宗事故至少记录人工整理证据用时、使用工具后用时、工程师独立判定的原因、首位候选是否命中、是否应提示证据不足。先冻结待评案例的原始预测，再回收独立工程师填写的标签。分别汇总命中、误判、库外、证据不足，以及配对整理用时。[盲评冻结与评分操作](../evaluation/PILOT_BLIND_REVIEW.md)当前故障库覆盖温控、张力、风机、辊面阻力与厚度质量影响。其他设备或新工艺术语需要现场样本扩充。

## Pilot Objective

在 4-8 周内验证：

- 能否减少工程师拼接证据的时间。
- 能否稳定生成可追溯诊断报告。
- 能否辅助新人完成标准排查流程。
- 能否帮助质量团队更快定位受影响物料窗口。

## Deployment Principle

第一阶段从设备系统读取历史导出文件。原始数据、映射和工程师回填保存在试点数据库，设备操作由现场人员按既有流程执行。

```mermaid
flowchart LR
  SCADA["SCADA / Historian"] --> RO["Read-only Connector"]
  ALARM["Alarm System"] --> RO
  QMS["QMS / Inline Inspection"] --> RO
  DOCS["SOP / Maintenance Records"] --> KB["Local Knowledge Store"]
  RO --> FP["ForgePulse Backend"]
  KB --> FP
  FP --> UI["Engineer Workbench"]
  FP --> REPORT["Work Order / Postmortem Report"]
```

## Data Sources

### Required for first pilot

- Sensor time series:
  - dryer temperature
  - web tension
  - line speed
  - fan frequency
  - drive current
  - thickness inspection
- Alarm logs:
  - timestamp
  - alarm code
  - severity
  - message
  - status
- SOP / manuals:
  - alarm explanation
  - standard checks
  - safety notes
- Maintenance records:
  - symptom
  - resolution
  - downtime
  - lessons learned

### Optional later

- MES work orders.
- Spare-part records.
- Direct integration with shift-management systems.
- Quality hold/release decisions.

## Pilot Architecture

### Option A: Offline demo / internal evaluation

- Synthetic or exported sample data.
- Local backend and frontend.
- No model token required.
- Best for first technical review.

### Option B: Plant internal read-only pilot

- Backend deployed on factory internal server.
- Data is exported periodically or read from replicas.
- No internet dependency.
- Reports reviewed by engineers before action.

### Option C: Edge / Ascend route

- Backend and model gateway deployed near production line.
- NPU used for local model inference or batch summarization.
- Sensitive production data stays inside factory network.

## Roles

| Role | Use Case |
|---|---|
| Equipment engineer | Root-cause diagnosis and maintenance work order |
| Quality engineer | Affected material window and quality risk |
| Production supervisor | Downtime impact and recovery status |
| Safety reviewer | Confirm safety boundary and intervention steps |

## Pilot Success Metrics

| Metric | Measurement |
|---|---|
| Initial diagnosis time | Time from alarm window selection to first structured diagnosis |
| Evidence completeness | Percentage of root-cause candidates with valid evidence |
| Report generation time | Time to produce postmortem draft |
| Engineer acceptance | Percentage of reports accepted after review |
| Knowledge reuse | Similar maintenance records correctly retrieved |

## Deployment Steps

1. Select one production line and 2-3 historical incidents.
2. Export sensor and alarm CSV files, then map their columns in the workbench.
3. Validate schema and evidence mapping.
4. Run deterministic diagnosis.
5. Compare results with historical engineering conclusions.
6. Tune fault mode definitions and thresholds.
7. Run a two-week shadow pilot.
8. Review value metrics and safety feedback.

## Expert Review Protocol

真实专家盲审需要外部设备或质量工程师参与，当前仓库不伪造该结果。建议试点时使用以下 1-5 分量表：

- 根因合理性。
- 证据完整性。
- 动作可执行性。
- 不确定性表达是否恰当。
- 是否愿意在影子试点中使用。

盲审材料不显示 golden expectation；专家先独立判断，再与 ForgePulse 输出比较。

## Risk Controls

- Reports are advisory.
- Engineer approval required before physical action.
- Safety notes are always shown.
- Unknown or insufficient evidence must be reported as uncertainty.
- No customer data should be included in public demos.
