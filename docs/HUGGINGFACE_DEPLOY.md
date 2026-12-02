# 部署公开工作台

公开工作台在 Hugging Face Space 的同一进程中提供网页和诊断 API，展示五个示例案例。静态演示由 GitHub Pages 提供。厂内数据导入、维修回填和访问权限另见[厂内试点手册](PILOT_DEPLOYMENT_PLAN.md)。

## 更新当前 Space

1. 在发布候选提交上通过自动化验收和原生 Safari 验证。将该提交同步到 GitHub 主分支，记录完整提交编号。
2. 打开 Space 仓库的 Dockerfile，将 `codeload.github.com/Athena-Fusion/ForgePulse/tar.gz/` 后的编号更新为已验收的 GitHub 提交。若构建步骤有变动，对照项目根目录的 [Dockerfile](../Dockerfile) 同步运行时依赖、公开案例和构建方式。
3. 若版本包含 Mac 离线包，在 Space 的对应发布分支上传 ZIP 和 `SHA256SUMS.txt`，核对实际下载文件的摘要。将下载链接固定到该分支的具体提交。
4. 在 Space 主分支一并更新 Dockerfile 和 README 里的使用说明与下载链接。保留 README 开头的 Docker SDK 配置和端口 7860。
5. 等待 Space 构建并启动。在工作台核对健康接口的版本和案例列表，切换案例、重新诊断并下载报告。核对静态演示和 GitHub Release 是否为同一版。

[Space 仓库](https://huggingface.co/spaces/Jiehu-Claire/forgepulse/tree/main) · [健康接口](https://jiehu-claire-forgepulse.hf.space/health) · [GitHub 发布记录](https://github.com/Athena-Fusion/ForgePulse/releases)

## 从源码运行容器

在仓库根目录执行以下命令，打开终端所在机器的本地工作台。

```sh
docker build -t forgepulse .
docker run --rm -p 127.0.0.1:7860:7860 forgepulse
```

[本地工作台](http://127.0.0.1:7860/) · [本地健康接口](http://127.0.0.1:7860/health)

## 公开演示的数据与模型设置

公开工作台使用默认的离线诊断引擎。运行时只需后端、编译后的网页、登记的示例案例和故障模式。厂方样本、维修数据库、开发缓存和密钥留在各自的使用环境。

在独立部署中启用可选模型复核时，将 `FORGEPULSE_MODEL_PROVIDER` 设为 `openai_compatible`，并配置 `FORGEPULSE_MODEL_BASE_URL`、`FORGEPULSE_MODEL_NAME` 和 `FORGEPULSE_MODEL_API_KEY`。密钥通过部署环境的 Secrets 设置。角色和存储配置见[权限与数据边界](SECURITY_AND_SAFETY_BOUNDARIES.md)。
