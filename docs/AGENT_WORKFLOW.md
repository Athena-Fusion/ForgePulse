# Agent Workflow

## Goal

ForgePulse 的 Agent 目标不是聊天，而是完成设备异常诊断工作流。

## Architecture: Two-Layer Diagnosis

ForgePulse 采用**双层架构**，这是其可信度的根基：

1. **确定性引擎（事实来源）** —— `diagnosis.py:_execute_diagnosis` 是纯确定性的
   8 步流水线。它产出所有结构化结论：诊断状态、根因候选、证据匹配分、
   推荐动作、工单。给定相同输入，输出逐字节相同（评估的 `deterministic_output`
   检查与反事实敏感性都依赖此性质）。

2. **LLM 复核层（咨询性）** —— 当配置了 OpenAI 兼容 provider 时，
   `model_provider.py:reason()` 在确定性结论产出后发起一次 LLM 调用，产出
   `AgentReasoning`：整体复核意见、每候选 rationale 润色、不确定性标记、安全重申。
   该层**永不覆盖**结构化字段；引用的证据 ID 与候选 ID 经白名单校验并在
   `diagnosis.py:_sanitize_reasoning` 处二次清洗；任何校验或传输失败都回退确定性原文。

LLM 复核默认关闭（`FORGEPULSE_MODEL_PROVIDER=offline`），通过 `?reasoning=llm`
或 provider 配置开启。评估脚本始终以 offline 模式运行，确保 76/76 不退化。

## Workflow

1. Intake
   - 读取案例 manifest。
   - 确认可用输入。
   - 标记缺失数据。

2. Normalize
   - 统一时间格式。
   - 对齐传感器和报警时间窗口。
   - 将 SOP 和维修记录切片。

3. Detect
   - 检查阈值越界。
   - 检查短时间突变。
   - 检查多变量同步波动。

4. Correlate
   - 将异常点与报警码关联。
   - 查找异常前后的人工记录。
   - 检索相似维修记录。

5. Diagnose
   - 生成根因候选。
   - 关联每个候选的证据。
   - 给出百分制证据匹配分和排查优先级。

6. Plan
   - 给出不停机检查项。
   - 给出需要停机确认的检查项。
   - 给出备件、安全和升级建议。

7. Deliver
   - 生成工单草案。
   - 生成复盘报告。
   - 输出不确定性和人工确认点。

## Root Cause Ranking Formula

规则引擎按以下权重合并匹配程度。

```text
score = alarm_match * 0.30
      + sensor_correlation * 0.25
      + sop_match * 0.20
      + maintenance_similarity * 0.15
      + operator_note_match * 0.10
```

工作台以百分制显示证据匹配分。伴随因素最高 82 分，质量影响最高 74 分；证据不足和证据冲突分别限制为 49 分和 59 分。维修回填保留工程师的独立结论，供后续排查参考。

## Required Output Sections

- Incident Summary
- Event Timeline
- Root Cause Candidates
- Evidence
- Immediate Actions
- Work Order Draft
- Postmortem Report
- Limitations
