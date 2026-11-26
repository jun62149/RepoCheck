# RepoCheck — Git 仓库接入体检

输入公开 GitHub 仓库链接，查看该 Commit 的项目完整度、跨平台风险、疑似凭据和可解释的接入就绪度评分。

## Docker 快速启动

在仓库根目录运行，需要 Docker Engine 和 Docker Compose。

~~~bash
docker compose up --build
~~~

打开 [http://localhost:8000](http://localhost:8000)，点击示例填充或输入自己的公开 GitHub 仓库。使用 `docker compose ps` 查看健康状态，使用 `docker compose down` 停止。Swagger UI 位于 [http://localhost:8000/docs](http://localhost:8000/docs)。若本机 8000 已被使用，可设置 `REPOCHECK_PORT`，例如在 PowerShell 运行 `$env:REPOCHECK_PORT='18000'` 后重跑 Compose，并访问 `http://localhost:18000`。

![使用扫描规则 2.2 和评分规则 1.1 的 RepoCheck 实拍报告](docs/screenshots/08-v22-report.png)

图中为当前界面扫描 RepoCheck 的固定历史提交 `387e647`。其余截图保留为相应交付阶段的记录。[历史交付实拍](docs/reports/FINAL_DELIVERY_REPORT.md#ai-使用与浏览器截图)

## 可以检查什么

- README 的安装、配置和启动线索，依赖清单，候选启动入口与跨平台相关文件。
- Windows 脚本、环境绑定绝对路径和疑似凭据。风险项单列规则置信度、处置判断及已识别的来源语境，支持按等级和类别筛选。对明确的合成数据、样例和容器内部路径保留脱敏线索。
- 五维接入就绪度和逐项原因。报告保留 Commit SHA、规则版本、实际覆盖和跳过项。
- 规则整改建议和可选 AI 接入建议。可先查看报告，再选择是否请求模型。

## Windows 和 Linux 本地开发

需要 Python 3.12、Git CLI 和 Node.js 22.12+ 或 24。Windows PowerShell：

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run typecheck
npm --prefix frontend run build
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn repocheck.api:app --host 127.0.0.1 --port 8000 --no-access-log
~~~

Linux 在独立的项目目录创建虚拟环境：

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run typecheck
npm --prefix frontend run build
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn repocheck.api:app --host 127.0.0.1 --port 8000 --no-access-log
~~~

Vue 开发时可在后端运行期间另起 `npm --prefix frontend run dev`，打开 `http://127.0.0.1:5173`。Vite 会将 API 请求转发至本地后端。构建后 FastAPI 在同源提供页面和 API。

~~~powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/api/v1/scans -Method Post -ContentType 'application/json' -Body '{"url":"https://github.com/petersimeth/basic-flask-template"}' | ConvertTo-Json -Depth 8
~~~

发布前在 Windows 复跑全量 pytest，165 项通过。相同代码的无网络 Docker 测试也通过 165 项。真实仓库验证涵盖六个固定 Commit 和两个独立留出仓库，报告分别列出风险命中、覆盖与评测边界。[精度审计](docs/reports/SCANNER_ACCURACY_V2_REPORT.md)

## 可选 AI 建议

默认可直接扫描和评分。启用建议时复制 `.env.example` 为本地 `.env`，按供应商文档填写 API 根地址、Key 和模型 ID，再启动服务。Compose 从项目根目录加载这些配置，本地 Uvicorn 启动命令加 `--env-file .env`。

| 变量 | 用途 |
| --- | --- |
| `AI_ENABLED` | 设置为 `true` 开启建议 |
| `AI_BASE_URL` | OpenAI 兼容 Chat Completions 的 API 根地址，如 `https://api.openai.com/v1`。应用会追加 `/chat/completions` |
| `AI_API_KEY`、`AI_MODEL` | 由服务端配置，密钥留在本地 |
| `AI_RESPONSE_MODE` | 默认 `auto`，依次尝试严格 `json_schema`、`json_object`、`text`。也可固定其中一种模式 |
| `AI_ENABLE_THINKING` | 默认 `auto`，对已验证的千问模型关闭思考，其余组合使用供应商默认行为。填 `true` 或 `false` 会显式发送 `enable_thinking` |
| `AI_MAX_TOKENS` | 默认 2048，支持 256–8192 的整数，供应商可能另有上限 |
| `AI_TIMEOUT_SECONDS` | 默认 20 秒，支持 1–60 秒，所有尝试共享这一超时 |

点击「生成 AI 建议」时，服务端发送限量脱敏摘要。只有供应商在 HTTP 400 或 422 的 JSON 错误中明确拒绝当前输出模式时，`auto` 才切换到下一种。若供应商明确拒绝思考参数，会在当前模式下省略参数再试。单次操作最多 3 个上游请求。普通文本模式接受完整 JSON 或单个 JSON 代码块，所有模式都使用同一套字段约束和敏感信息检查。

- 认证或额度失败时，核对 Key、访问权限和账单。模型不可用时核对模型 ID，端点找不到时检查根地址。
- 若供应商报输出模式不支持，可使用 `auto` 或按其文档固定支持的模式。输出截断时，检查思考设置及 Token 预算。结构不合格时，页面会显示格式错误。
- 限流、超时或网络异常时，按页面提示稍后再试。AI 未配置或调用失败时，扫描、确定性评分和规则整改建议仍可使用。

Docker Compose 已实测千问 OpenAI 兼容接口（`maas.qianwenaiapi.com`）的 `deepseek-v4.1-flash`。扫描 `octocat/Hello-World` 后，AI 建议接口返回 HTTP 200，接入就绪度为 68/100。其他供应商、模型及回退场景目前只有 Mock 验证，接入新模型时需单独实测。[验证过程](AI_USAGE.md#通用-llm-接口兼容性增强)

## 系统架构

~~~mermaid
flowchart LR
    B[Vue 3 工作台] --> A[FastAPI 同源 API]
    A --> G[Git CLI 浅裸克隆]
    G --> T[固定 Commit 的树和 Blob]
    T --> S[静态规则与覆盖统计]
    S --> R[确定性评分与风险汇总]
    R --> B
    R --> M[短期脱敏摘要]
    B -->|用户请求建议| M
    M --> O[可选模型与结构校验]
    O --> B
~~~

扫描先固定默认分支 Commit，再按 Git 对象读取普通文件。当前扫描规则 `2.2`，评分版本 `1.1`，文档 20、依赖 15、启动 20、跨平台 20、安全性 25。明确的测试、示例或容器语境线索保留在报告中，排除于扣分。部分扫描返回暂定分和具体覆盖限制，失败不返回有效分。README 线索和启动文件属于静态证据，零规则命中表示该扫描范围内没有匹配。[基础扫描规则](docs/reports/STAGE1_DELIVERY_REPORT.md#4-完整规则清单) · [原评分细则](docs/reports/STAGE3_DELIVERY_REPORT.md#2-确定性评分规则) · [风险判定与评测](docs/reports/SCANNER_ACCURACY_V2_REPORT.md)

## 仓库更新追踪设计

当前每次请求扫描一次默认分支的固定快照。响应有仓库标识、`commit_sha`、UTC 扫描时间、`scan_rule_version`、`score.score_version`、扫描状态和覆盖限制。`report_id` 只引用短期 AI 摘要。以下为未来的复用与更新设计。

### 发现更新和复用报告

用受同一地址白名单、协议和 TLS 规则约束的 `git ls-remote --symref <url> HEAD` 查询默认分支和 SHA。可用同等受限的 GitHub API 替代。比较上次报告的 SHA，并记录默认分支切换。同一 SHA 且配置兼容时可复用。新 SHA 触发更新分析。探测与克隆之间若 HEAD 变化，以实际读取的 Commit 标记报告。

报告键由规范化 GitHub 仓库标识、Commit SHA、扫描规则版本、评分规则版本、扫描配置及覆盖预算组成。完整报告和部分报告分开管理，部分覆盖的缓存保持其原有状态。规则、限制和配置变化时重新检查缓存是否适用。

### 减少全量重算

在两个 Git 树都可得时，用 `git diff-tree -r -z` 定位增删改和重命名。按 Blob ID 及相关内容规则、解码和读取预算复用文件内容分析。新路径、模板命名、文档或示例语境仍会改变规则结果，重命名后按新路径重判。README 或依赖和入口变化会影响全局证据。覆盖、文件分组、风险汇总和评分基于新树重算。浅克隆无法取得旧 Commit 或可靠差异时，对新快照执行完整扫描。

### 网络失败或限流

持久化后可保留上一次有效报告，附上旧 Commit、生成时间和过期状态。GitHub 限流或短暂网络错误按有限次数退避重试，结合上游 `Retry-After` 和抖动。仍失败时保留错误和最近可用结果。没有历史结果则直接显示失败原因。这些复用、持久化和更新流程目前属于设计。

## 安全与限制

- 获取地址限 GitHub HTTPS 根地址。Git 禁用重定向、互动凭据及未受控配置继承。仓库代码不执行，符号链接和子模块不展开。
- Compose 默认仅发布到 `127.0.0.1:8000`，以非 root 身份运行一个应用进程。Git 临时目录为 384 MiB tmpfs；应用内 128 MiB 克隆检查是轮询软阈值。tmpfs 的使用计入容器内存。
- 静态规则无法证明能启动或没有秘密。当前覆盖默认分支，超大文件、非支持编码、子模块、Git LFS 内容和预算外文件可能遗漏。AI 输出需要人工复核。
- Python 的语法分析及容器上下文识别覆盖有限。测试或文档里缺少明确样例证据的凭据形态仍会提示核验。留出仓库没有高、中风险样本，尚无法估计独立可处置风险精确率或真实召回率。

[最终交付报告与实测数据](docs/reports/FINAL_DELIVERY_REPORT.md) · [AI 使用与真实反例](AI_USAGE.md) · [阶段验证与截图](docs/reports/STAGE3_DELIVERY_REPORT.md)
