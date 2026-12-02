---
title: ForgePulse
emoji: 🏭
colorFrom: indigo
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# ForgePulse

涂布产线历史事故诊断工作台。工程师可以从候选根因追到报警、采样原始行、交班记录和 SOP，再把实际维修结果、复测情况与当时的诊断一起归档。

[在线工作台](https://jiehu-claire-forgepulse.hf.space/) · [静态演示](https://athena-fusion.github.io/ForgePulse/) · [Mac 离线包](https://github.com/Athena-Fusion/ForgePulse/releases/latest)

## 选择使用方式

| 入口 | 可以做什么 |
| --- | --- |
| 在线工作台 | 用 5 个示例案例查看证据、重新诊断和导出报告。公开演示使用离线规则引擎。 |
| 静态演示 | 浏览同一组案例的预生成结果和报告。 |
| Apple 芯片 Mac 离线包 | 导入自己的采样、报警和交班记录，复用点位与配方映射，保存维修版本，下载保存时的诊断原文。解压后双击 **启动 ForgePulse.command**。 |

先看一个案例时，可以从首位候选展开「评分依据与证据」，点证据编号查看出处。证据匹配分表示规则支持度，现场命中率仍需用独立维修结论检验。[示例报告](app/frontend/public/api/cases/coating_line_airflow_002/report.md) · [数据契约](docs/DATA_CONTRACTS.md)

## 厂内使用

离线包自带运行时，案例与维修记录保存在当前用户的资料库。多人部署可配置独立工程师与只读密钥。系统只读取设备数据，维修结果写入工作台。可选的模型复核使用兼容 OpenAI 的接口，保留确定性引擎的排名与处置结果。[启动与迁移](scripts/macos/使用说明.md) · [厂内试点手册](docs/PILOT_DEPLOYMENT_PLAN.md) · [权限与数据边界](docs/SECURITY_AND_SAFETY_BOUNDARIES.md)

现场盲评先冻结维修前的输入及系统预测，再由独立工程师复核，记录首位命中、证据不足及人工整理用时。[盲评操作](evaluation/PILOT_BLIND_REVIEW.md) · [公开涂布数据复核](evaluation/PUBLIC_COATING_REVIEW.md) · [市场调研](docs/BUSINESS_VALUE.md)

## 开发与验证

从仓库根目录运行，使用 Python 3.11 或更新版本和 Node.js 22.12 或更新的兼容版本。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e "./app/backend[dev]"
npm ci --prefix app/frontend
.venv/bin/python -m uvicorn forgepulse_api.main:app --reload --port 8000
```

在另一个终端的仓库根目录运行 `npm run dev --prefix app/frontend`，打开终端给出的地址。配置项见 [.env.example](.env.example)。

```sh
.venv/bin/python -m pytest app/backend/tests -q
npm test --prefix app/frontend
.venv/bin/python evaluation/evaluate_cases.py
.venv/bin/python scripts/export_static_api.py
npm run build --prefix app/frontend
npm run smoke --prefix app/frontend
```

Apple 芯片 Mac 可用可迁移的 CPython 3.11（python-build-standalone）创建上面的虚拟环境，再运行 `.venv/bin/python scripts/package_macos.py` 生成离线包。[容器与 Hugging Face 部署](docs/HUGGINGFACE_DEPLOY.md)

## License

MIT
