# RepoCheck Stage 3 交付报告

交付日期为 2026-11-26（北京时间）。Stage 2 实现基线为 `0ecea882863e33b7821d6244b91d7d506155d253`，工作起点为 `46de13fe1e6203f9e65d0b0db5919544f9e19eae`。Stage 3 实现提交为 `bd3e0f785ca8ba438d6a49632c35d50717babf35`。

## 1. 实现范围

中文单页工作台集成公开 GitHub 仓库扫描、报告覆盖信息、五维接入就绪度评分、项目完整度、规则风险筛选和按需 AI 建议。已有 URL 限制、Git 裸克隆、Commit 固定、对象读取、资源限制和脱敏保持原实现。Stage 1 和 Stage 2 的 82 项测试以及 Stage 2 的修复前原始失败证据均保留。

工作台展示仓库链接、可复制的 Commit SHA、GMT+08:00 报告时间、文件数、已读字节和跳过原因。文件证据可展开，风险列表按严重程度和类别筛选，每页最多 8 条。已识别的启动入口以候选证据呈现，仓库和模型文本只用普通 Vue 插值渲染。

## 2. 确定性评分规则

评分版本为 `score_version=1.0`。各维度独立计算并限制在 0 到各自满分之间。维度原因包含固定 ID、证据类型、实际计入的带符号分值和解释，原因分值总和等于维度分。总分是五个维度之和。时间、AI 输出和命中顺序均不参与计算。

| 维度 | 满分 | 完整规则 |
| --- | ---: | --- |
| 项目文档完整度 | 20 | 有 README 加 8 分。已见安装、配置、启动线索各加 4 分，每类只计一次。README 内容可以提供标题或命令线索。 |
| 依赖管理完整度 | 15 | 有任意受支持的依赖清单或锁文件，计 15 分。有受支持的运行时入口线索却未见清单，计 0 分。缺少适用的生态线索时记 15 分中性分并标识 `not_applicable`。 |
| 启动入口完整度 | 20 | 有至少一个候选启动入口加 14 分，有 README 启动线索再加 6 分。多个候选只计一次。 |
| 跨平台兼容性 | 20 | 以 20 为可见风险基线。有 Windows 相关脚本且没有 POSIX 启动脚本或跨平台相关文件，扣 4 分一次，提示核查启动链。非 `info` 的硬编码路径按不同规则各扣 4 分，最多扣 12 分。文档、示例路径不扣分。 |
| 敏感信息安全性 | 25 | 观察基线 25 分。至少有一个高风险疑似凭据命中时扣 20 分一次。至少有一个中风险入库 dotenv 命中时扣 5 分一次。部分扫描再暂缓计入最多 10 分，最低归零。 |

完整扫描等级为 90–100 接入条件良好，75–89 基本具备接入条件，60–74 需要部分整改，0–59 建议优先整改。凭据扣分集中在安全性维度，可见的一次高风险命中就扣 20 分，规则列表仍独立突出严重程度。README 和启动入口分开计分，用于区分存在静态入口与说明是否可见。Windows 脚本扣分表达缺少替代启动线索，适用平台仍需人工核对。

`completed` 返回 `confidence=static` 和常规等级。`partial` 保留可计算分数，使用 `confidence=provisional` 与 `grade=provisional`，安全性最多 15 分。页面显示「暂定评分」及具体的跳过和警告，未知覆盖范围仍可能存在风险。`failed` 的 `score`、`risk_summary` 和 `report_id` 均为空。静态评分不表达统计置信度或实测运行能力。

## 3. 风险汇总和 API

`POST /api/v1/scans` 保留原有状态码及 Commit、完整度、覆盖、风险、警告和错误字段，追加 `score`、`risk_summary` 和 `report_id`。`risk_summary` 提供：

- 可见的高、中、低、信息级数量以及每个类别、规则的命中数。
- 最多 6 条主要命中，按严重度、类别、规则、脱敏路径、行号等稳定排序。风险命中数可能包括同一位置命中的不同规则。
- 基于去重展示路径计算的受影响文件数。覆盖不足、风险截断或展示标签因脱敏、编码、长度发生合并时，以 `affected_files_lower_bound` 标示下界。`truncated` 单独标示 `finding_limit` 导致的留存截断。
- 按规则聚合的整改建议。新字段只复用扫描器已脱敏的证据和标签，建议来自固定文本。

`POST /api/v1/advice` 接收 `{"report_id":"<32 位十六进制短期引用>"}`。成功返回校验后的 `summary`、按优先级排列的 `actions`、`preparation` 和 `manual_checks`。失败返回 `status=unavailable` 及固定的 `error.code` 和消息。`404` 表示报告快照不可用，`422` 表示请求参数不合法，`429` 表示 AI 并发槽忙，`502` 表示上游或格式失败，`503` 表示未配置或未启用，`504` 表示超时。`/health` 与 `/openapi.json` 继续可用。

## 4. 前端结构和运行

~~~text
frontend/
  index.html
  package.json, package-lock.json, tsconfig.json, vite.config.ts
  src/
    main.ts, App.vue
    ScorePanel.vue, EvidencePanel.vue, RiskPanel.vue
    types.ts, presentation.ts, styles.css
~~~

Vue 3 负责状态和组件，TypeScript 检查 API 视图数据，Element Plus 提供表单、按钮和反馈。ECharts 渲染有数值标签的环形图，五条水平进度条呈现各维度。首次展示报告时才加载评分图表。Vite 生产构建由 FastAPI 在同源根路径提供，开发代理连接后端回环地址。 [Vite 代理](https://vite.dev/config/server-options.html#server-proxy) · [ECharts 按需导入](https://echarts.apache.org/handbook/en/basics/import/)

Windows 实际执行的安装、类型检查和构建命令如下。环境为 Python 3.12.7、Node v24.20.0、npm 11.19.0。

~~~powershell
.\.venv\Scripts\python.exe -m pip install python-dotenv==1.2.2
npm --prefix frontend ci --no-audit --no-fund
npm --prefix frontend run typecheck
npm --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn repocheck.api:app --host 127.0.0.1 --port 8000 --no-access-log
npm --prefix frontend run dev -- --strictPort
~~~

`npm ci` 安装 76 个包，提示 npm 的 esbuild 脚本策略。类型检查退出码 0。Vite 7.3.8 构建完成，入口 JS 183.02 kB，评分图 JS 352.95 kB，最终构建无大 chunk 警告。后端 `pip check` 返回 `No broken requirements found.`。实际请求 Vite 的 `5173/` 和 `5173/health` 均为 HTTP 200，错误 URL 经 `5173/api/v1/scans` 返回后端的 `422 invalid_repository_url`。

## 5. 真实浏览器验证和截图

Playwright CLI 驱动 Microsoft Edge。桌面视口使用 1440 × 1050，移动宽度使用 390 CSS 像素。

| 数据来源 | 实际操作与结果 |
| --- | --- |
| 公网 GitHub，端口 8000 | 点击快捷示例后提交 `octocat/Hello-World`。等待期间输入框和按钮禁用，未显示虚构进度。真实 `POST /api/v1/scans` 返回 200。显示 68 分、扫描完成、1 个文件、13 字节和无规则命中。 |
| 公网 GitHub，端口 8000 | 复制按钮写入完整 SHA，Playwright 从剪贴板读回一致。点击生成建议后真实 HTTP `503 ai_unconfigured`，评分和基础建议区保留。 |
| 合成 Git fixture，端口 8001 | 提交 `https://github.com/example/local-fixture`，后端读取本机测试 Git 对象。实际 HTTP 200，评分 67，规则命中为高 5、中 3、低 1、信息 1。展开 README 显示「安装 · 标题、命令」，展开依赖显示 `requirements.txt`。 |
| 合成 Git fixture，端口 8001 | 选择「高风险」和「Windows 脚本」显示零匹配，再选「敏感信息」并展开，显示「疑似待确认」和 `[REDACTED]`。AI 接口返回 `503`，仍展示 6 条规则整改建议。 |
| 部分合成 Git fixture | 提交 `https://github.com/example/local-fixture-partial`，文件预算限制为 512 B。显示「部分完成」「暂定评分」和 `file_size_limit=1`。390 像素宽时文档实际滚动宽度为 390。 |
| Edge 客户端验证 | 非法 URL 显示行内提示。切换浏览器离线后请求显示连接失败，恢复联网后通过「重新体检」得到相同 fixture Commit 和评分。 |
| Edge 模拟结构化错误响应 | 注入 `502 clone_failed`、`504 clone_timeout` 和 `429 scan_slots_busy`，分别显示对应中文提示，三个状态都没有展示评分。最终应用的新浏览器会话初始页控制台为 0 错误、0 警告。 |

公网报告的 Commit SHA 为 `7fd1a60b01f91b314f59955a4e4d4e80d8edf11d`，独立使用相同隔离配置的 `git ls-remote https://github.com/octocat/Hello-World.git HEAD` 返回相同 SHA。 [公开小仓库](https://github.com/octocat/Hello-World)

合成数据由 `tests/stage3_browser_fixture.py` 生成，只在 QA 入口启用。复查时可启动以下命令并打开 `http://127.0.0.1:8001/`。

~~~powershell
$env:AI_ENABLED='false'
.\.venv\Scripts\python.exe -m uvicorn --app-dir tests stage3_browser_fixture:app --host 127.0.0.1 --port 8001 --no-access-log
~~~

下列 PNG 来自运行中的应用。风险、降级和部分扫描使用合成测试 Git 数据。

- [初始工作台](docs/screenshots/01-initial-workbench.png)
- [真实 GitHub 完整报告](docs/screenshots/02-github-report.png)
- [风险筛选与展开证据](docs/screenshots/03-risk-filter.png)
- [AI 未配置时的规则建议](docs/screenshots/04-ai-fallback.png)
- [部分扫描报告](docs/screenshots/05-partial-report.png)

## 6. AI 配置和边界

服务端使用 `AI_ENABLED`、`AI_BASE_URL`、`AI_API_KEY`、`AI_MODEL`、`AI_TIMEOUT_SECONDS`。默认关闭，`.env.example` 留空密钥和模型。可通过 Uvicorn 的 `--env-file .env` 读取本地配置。上游使用 `/chat/completions` 的 JSON 模式。基地址来自服务端，使用 HTTPS，回环地址允许 HTTP。不跟随重定向。用户请求不接收供应商地址、模型参数或扫描结果。配置密钥只用于上游 Authorization 头。

扫描响应立即返回评分和规则建议。服务端把评分、固定理由、覆盖计数、分类统计和至多 6 条无路径的规则证据保留为短期快照。每个进程最多 32 个引用，有效期 10 分钟。快照不包含仓库名称、文件路径、源码、README 原文、Git 凭据或环境变量。提示词明确把数据当作不可信证据，没有提供 Git、Shell、文件读取或工具调用能力。

AI 并发上限为每进程 2，整体超时配置限 1–60 秒，输出请求上限为 900 tokens，上游响应体最多 64 KiB，单次结构化内容最多 8192 字符。Pydantic 拒绝未知字段并校验字段类型、长度、列表大小和优先级。含配置密钥或被识别为疑似凭据的模型文本被拒绝。模型内容保存在独立响应，评分 API 保持确定性。未配置、超时、无效 JSON、未知字段和上游失败继续提供基础规则整改建议。

真实付费或自托管模型未调用。有效模型输出通过 HTTPX Mock 验证，包括优先级排序和保证不覆盖评分。浏览器验证的是 AI 未配置降级。

## 7. 自动化验证

| 验证 | 实际结果 |
| --- | --- |
| Stage 2 原有测试，改动前运行 `python -m pytest -q` | Windows `82 passed in 9.03s` |
| 新增评分和 AI 测试，`python -m pytest -q tests/test_stage3_scoring.py tests/test_stage3_advice.py` | Windows `25 passed in 2.80s` |
| 全量回归，`python -m pytest -q` | Windows `107 passed in 13.37s`，WSL Ubuntu `107 passed in 2.77s` |

评分测试覆盖五维分数及原因、缺少 README 或入口、生态不适用、凭据扣分、重复风险、Windows 与替代入口共存、示例路径、部分和失败、边界及确定性。AI 测试覆盖缺少密钥、Mock 成功、超时、无效 JSON、非法字段、超长内容、上游错误、安全摘要、快照容量和有效期。现有扫描器、Git 获取与规则模块和 Stage 2 原始验证记录通过 Git 比对保持一致。 [AI 使用记录](AI_USAGE.md)

## 8. 局限与交付状态

- 评分继承静态扫描的规则覆盖和预算，可能遗漏非典型生态或配置。高分项目仍需在目标环境安装、运行并审核凭据线索。
- 浏览器验证覆盖 Windows Edge 桌面和移动宽度模拟，尚未进行其他浏览器或移动设备矩阵验证。AI 快照为单进程内存数据，重启、过期、驱逐或跨进程可能要求重新扫描。
- 下一阶段可补充真实模型供应商验证、部署和操作文档、尽可能稳定的公网演示测试，以及最终交付所需的远程仓库。当前提交为本地交付。
- 实现提交 `bd3e0f785ca8ba438d6a49632c35d50717babf35`。本报告、README、AI 使用记录与截图随后单独提交。最终 `main` 工作树干净、未配置远程，使用 `git status --porcelain` 和 `git remote -v` 复核。
