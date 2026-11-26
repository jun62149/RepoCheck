# RepoCheck 最终交付报告 · Stage 4 与 Stage 5

交付日期为 2026-11-26（北京时间）。Stage 3 实现基线 `bd3e0f785ca8ba438d6a49632c35d50717babf35`，本阶段从 `068fab7f3d7a6fce57ad13a56bea6a440b6796cb` 开始。最终实现提交为 `00c6ae5dbf102b90e1704750864d615b2184d0df`。

## 招聘方要求与验收

| 要求 | 状态 | 依据 |
| --- | --- | --- |
| 输入公开 GitHub 链接完成核心体检 | PASS | Compose 中实际请求两个公开仓库，均返回 200 和实际扫描 Commit。 |
| README、依赖清单和启动入口 | PASS | Flask 示例识别出安装和启动命令、`requirements.txt` 及候选入口 `app.py`。 |
| Windows 脚本、硬编码路径、疑似敏感信息 | PASS | 最终 Pytest 和合成 Git fixture 验证识别与脱敏，浏览器展开证据并验证高风险提示。 |
| 可视化报告、就绪度评分、风险清单 | PASS | Edge 验证五维评分、文件展开、风险筛选、部分报告和失败无分。 |
| 可选 AI 建议接口与降级 | PASS | Mock 覆盖结构化输出及异常，实际 Compose 和浏览器均验证 `503 ai_unconfigured` 与规则建议。 |
| 真实模型调用 | BLOCKED | 项目根目录没有项目负责人提供的 `.env`，本次没有真实供应商调用。 |
| Docker 一键构建、启动与健康检查 | PASS | 实际构建并健康启动，验证 Web、API、容器内回归和停止清理。 |
| 本机默认 8000 端口实跑 | PARTIAL | Compose 解析默认映射为 `127.0.0.1:8000`。本机 8000 已被已有服务占用，实跑用 `REPOCHECK_PORT=18000` 验证。 |
| 更新追踪 | DESIGN_ONLY | README 说明版本键、Git Blob 复用、差异分析、全量回退、限流和旧报告标注。 |
| 提供 AI 使用记录与真实错误 | PASS | 保留三个独立反例、Stage 2 原始失败输出、修复结果及 Git 历史。 |
| 招聘方验收用 GitHub 仓库链接 | BLOCKED | 最终发布需项目负责人确认。当前交付为本地 Git 仓库。 |
| 用户系统、数据库、定时调度等 | NOT_APPLICABLE | 招聘笔试阶段范围外。 |

## 功能与架构

Vue 3、TypeScript、Element Plus 和 ECharts 工作台由 FastAPI 同源提供。HTTP 扫描固定默认分支 Commit，Git 浅裸克隆后按对象读取和执行静态规则，返回完整度、覆盖、风险与五维评分。界面支持按严重度和类别筛选，展示脱敏证据、规则建议和实际 Commit。风险数量按规则命中统计。发现高风险疑似凭据时，在分数之外显示优先整改提示。扫描规则版本 `2.0` 进入报告，评分规则保持 `1.0`。

AI 使用独立接口及短期脱敏摘要，服务端限定字段与输出长度并校验模型 JSON。模型和 Git 互不调用，AI 不参与评分。Compose 构建包括 Node 前端、Python 3.12 运行阶段及用于回归的测试阶段。生产阶段运行一个 Uvicorn 应用进程。 [架构图与启动](../../README.md#系统架构) · [评分算法](STAGE3_DELIVERY_REPORT.md#2-确定性评分规则)

## 最终测试与实际运行

开始前 `main` 干净，Stage 3 基线的 Windows `python -m pytest -q` 为 `107 passed in 12.48s`，前端类型检查和生产构建通过。最终新增一项 API 规则版本回归，并加入可复跑的 Playwright 界面测试。

| 验证 | 实际命令与结果 |
| --- | --- |
| Windows Python 3.12.7 | `.\.venv\Scripts\python.exe -m pytest -q` → `108 passed in 12.95s` |
| WSL Ubuntu Python 3.14.4 | `wsl -d Ubuntu --cd /mnt/c/docm/projects/RepoCheck --exec /tmp/repocheck-stage1-venv/bin/python -m pytest -q` → `108 passed in 2.36s` |
| Docker Python 3.12.16 | `docker build --target test -t repocheck-validation-test:local .`，`docker run --rm repocheck-validation-test:local` → `108 passed in 1.36s` |
| 最终前端检查 | `npm --prefix frontend run typecheck` 退出 0。`npm --prefix frontend run build` 退出 0，Vite 7.3.8 用时 5.83 秒。镜像构建中再次执行类型检查和构建。 |
| Compose 与健康 | Docker 客户端和服务端 29.8.0，Compose 5.5.1。`docker compose config --quiet` 通过，带本机端口覆盖的 `up --build -d --wait` 返回 healthy。 |
| 浏览器验证 | Playwright CLI 驱动 Edge，真实 Compose 应用扫描并展开 README 命令、候选启动入口。合成 Git fixture 验证高风险提示、风险筛选、脱敏、暂定评分、失败无有效分、AI 降级以及 390 CSS 像素下长路径和 SHA 布局。 |

Compose 构建出的镜像首次启动因已有服务占用 8000 失败。保留默认 8000，并提供 `REPOCHECK_PORT` 处理此类冲突。实际验证命令如下。

~~~powershell
$env:REPOCHECK_PORT='18000'
docker compose -p repocheck-validation config --quiet
docker compose -p repocheck-validation up --build -d --wait --wait-timeout 60
docker compose -p repocheck-validation ps
~~~

`http://localhost:18000/` 和 `/health` 实测 HTTP 200。`docker inspect` 核对健康状态、非特权模式、空绑定挂载、只读根层和 `127.0.0.1:18000→8000`。容器内核对的数据如下。

| 检查项 | 容器内或引擎实际值 |
| --- | --- |
| 运行用户与 Git | UID/GID `10001:10001`，Git 2.39.5 |
| CPU | `cpu.max = 200000 100000`，即 2 核额度 |
| 内存 | `memory.max = 1073741824`，即 1 GiB |
| 进程 | `pids.max = 256` |
| 临时目录 | `/tmp/repocheck` 可创建并清理临时目录，`statvfs` 容量 `402653184` 字节，即 384 MiB |
| 构建隔离 | 容器中不存在 `.env`、`.env.example`、`.git`、`.venv`、`node_modules`、测试目录和 Docker Socket |
| 清理 | 全部扫描及独立 SHA 核对后临时根为空。`docker compose -p repocheck-validation down` 已移除本次验证容器和网络，测试容器通过 `--rm` 清理。 |

384 MiB 是此部署实际 tmpfs 容量，相关使用计入容器内存。仓库获取代码按目录文件逻辑大小采样，128 MiB 为应用软阈值，两次采样之间可以超出。有限的临时空间与内存也可能使大型仓库提前失败。 [Docker Compose 服务配置](https://docs.docker.com/reference/compose-file/services/) · [Docker tmpfs](https://docs.docker.com/engine/storage/tmpfs/)

## 真实 GitHub 扫描证据

两个仓库均从 Compose 中通过真实 `POST /api/v1/scans` 在首次请求返回 HTTP 200。从容器内使用相同隔离配置独立执行 `git ls-remote ... HEAD`，均与报告 SHA 一致。

| 仓库 | 报告状态与 SHA | 覆盖和评分 | 文件与风险 |
| --- | --- | --- | --- |
| `octocat/Hello-World` | `completed` · `7fd1a60b01f91b314f59955a4e4d4e80d8edf11d` | 1/1 个文本文件，13 B，68/100。五维 `8 / 15 / 0 / 20 / 25`。 | 发现 README，未识别说明线索、依赖或启动入口。高、中、低、信息均为 0。 |
| `petersimeth/basic-flask-template` | `partial` · `495619bb1bba095497d4b79d3e2977c97201d82b` | 12 个普通文件，其中 11 个读取并扫描，共 8,774 B。1 个文件超出单文件尺寸。86/100 暂定，五维 `16 / 15 / 20 / 20 / 15`。 | `README.md` 命中安装和启动命令。检测到 `requirements.txt`、候选 `app.py`。已扫描范围的四级风险命中均为 0。 |

这两份报告描述静态文件证据。对 Flask 仓库，页面同时显示「部分完成」「暂定评分」和文件大小跳过原因。丰富的风险截图源自合成 Git fixture。 [Hello-World 源仓库](https://github.com/octocat/Hello-World) · [Flask 示例源仓库](https://github.com/petersimeth/basic-flask-template)

非法本地文件地址在真实 Compose API 返回 `422 invalid_repository_url`，`score=null`。该模型关闭的容器上，对 Flask 的有效 `report_id` 发起 `POST /api/v1/advice`，返回 `503 ai_unconfigured`。Mock 测试覆盖成功、超时、无效 JSON、非法字段、密钥回显和不改变确定性评分。真实 AI 供应商及其 JSON 模式兼容性待配置后验证。

## 更新追踪与限制

已实现固定 Commit 报告、扫描与评分版本、UTC 扫描时间、扫描状态和覆盖限制。当前每次请求扫描一个默认分支快照，`report_id` 仅用于单进程内的短期 AI 摘要。README 的默认分支更新发现、缓存键、Blob 复用、重命名重判、全局重算、回退与限流属于设计。 [仓库更新追踪设计](../../README.md#仓库更新追踪设计)

当前限制包括默认分支和 Git 浅克隆覆盖、规则可能漏检及误判、资源预算外文件、非支持编码、Git LFS 原始对象和子模块。评分属于静态接入条件。结果不能证明目标项目能运行或绝对安全。Docker 验证使用 Windows 上的 Linux Engine，默认面向本机使用。瓶颈和更广泛浏览器、网络及真实模型供应商组合未做全面测试。

## AI 使用与浏览器截图

AI_USAGE 随附分工、原实现、ChatGPT 辅助审查提出的反例、真实失败输出、修复和回归。三个主要案例分别是正则调用令整行硬编码路径被漏检、合成 PAT 通过响应路径泄露、README 缺少标准标题时漏检安装和启动命令。Stage 2 原始失败输出 SHA-256 仍为 `494b365c1c34ce1a0a8ab1303bd6d4077e3262e1e6b19a83090b4bf409ed8668`。 [AI 使用记录](../../AI_USAGE.md) · [原始失败证据](../stage2-before.txt)

- [初始工作台](../screenshots/01-initial-workbench.png)
- [Compose 中真实 Flask 仓库报告](../screenshots/06-compose-flask-report.png)
- [合成风险筛选和脱敏证据](../screenshots/03-risk-filter.png)
- [AI 未配置时的规则建议](../screenshots/04-ai-fallback.png)
- [合成部分扫描与高风险提示](../screenshots/07-priority-and-partial.png)

## 发布前检查与 Git

对工作区未忽略文件、暂存区、已跟踪文件和可达提交中的文本 Blob 与文件名按模式检查。未确认真实凭据、私钥块、代理认证 URL，未发现真实 `.env`、虚拟环境、依赖缓存、IDE 配置、调试日志、临时仓库、外部原始附件或超过 2 MiB 的提交文件。检测到的凭据形状来自已标注的测试 fixture 和 Stage 2 原始失败记录。旧报告与原始测试输出保留了历史工作区路径，Git 历史保留既有作者署名。模式检查覆盖常见形态，历史证据没有改写。Docker 使用构建上下文允许列表，并通过容器内路径检查验证排除项。

本地 `main` 实现提交 `00c6ae5dbf102b90e1704750864d615b2184d0df`。本报告单独提交，父提交为该实现提交。最终工作树干净，没有配置远程。可用 `git log -2 --oneline`、`git status --porcelain`、`git remote -v` 核对。当前未创建远程仓库、推送或发布 Release。

## 建议的 GitHub 仓库信息

- **名称** `repocheck`
- **描述** 面向公开 GitHub 仓库的静态接入体检，提供可解释评分、覆盖统计与脱敏风险报告。
- **Topics** `static-analysis` · `git` · `fastapi` · `vue3` · `docker` · `secret-scanning`

以下说明可随仓库链接一并提交。

> 您好，RepoCheck 的源码与验收证据位于〔仓库链接〕。在仓库根目录执行 `docker compose up --build` 后打开 `http://localhost:8000` 即可试用。报告标注实际 Commit、扫描覆盖、确定性接入评分及脱敏风险。README 包含部署和更新追踪设计，AI_USAGE.md 保留真实反例、失败输出和修复过程。
