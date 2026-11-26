# RepoCheck

RepoCheck 对公开 GitHub 仓库的默认分支 Commit 做静态体检。中文 Web 工作台展示项目完整度、可解释的接入就绪度评分和脱敏的风险清单。扫描报告标注实际 Commit 和覆盖范围，实际运行能力需要单独验证。

## 安装

需要 Python 3.12、PATH 中可用的 Git CLI 和 Node.js 22.12+ 或 24。Windows PowerShell 示例：

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run typecheck
npm --prefix frontend run build
.\.venv\Scripts\python.exe -m pytest -q
~~~

Linux 上使用 `python3.12 -m venv .venv`，将上述 Python 可执行路径换为 `.venv/bin/python`。只运行 API 时可安装 `requirements.txt`。

## 配置与启动

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn repocheck.api:app --host 127.0.0.1 --port 8000 --no-access-log
~~~

构建完成后打开 [RepoCheck 工作台](http://127.0.0.1:8000/)，可快捷填充小仓库 `octocat/Hello-World`。开发 Vue 时，可另开终端运行 `npm --prefix frontend run dev`，在 `127.0.0.1:5173` 访问，Vite 将 API 请求转发到 `127.0.0.1:8000`。

Swagger UI 位于 `/docs`，OpenAPI 定义位于 `/openapi.json`。可在 Swagger 发起扫描，也可用 PowerShell。

~~~powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/scans -Method Post -ContentType 'application/json' -Body '{"url":"https://github.com/octocat/Hello-World.git"}' | ConvertTo-Json -Depth 8
~~~

输入接受 `https://github.com/owner/repository`，支持可选的 `.git` 后缀和末尾斜杠。请求同步返回。健康检查验证 API 进程可响应。

| 扫描状态 | HTTP | 含义 |
| --- | --- | --- |
| `completed` | 200 | 扫描在配置预算内完成。覆盖字段可包含二进制、符号链接、子模块等既定排除项。 |
| `partial` | 200 | 返回已取得的证据，并在 `warnings` 或 `coverage.skipped` 说明遗漏。 |
| `failed` | 4xx / 5xx | 校验、容量、克隆或读取失败。结构化原因见 `error.code`。 |

`commit_sha` 是实际扫描的默认分支 Commit。时间字段使用 UTC。README 的 `sections: null` 表示未分析文本，空数组表示已分析但未识别到线索。`section_evidence` 以 `heading` 和 `command` 标明线索来源。默认预算和 Git 对象扫描详见[开发决策](docs/decisions.md)。历史基线与规则变更见[Stage 1 交付报告](STAGE1_DELIVERY_REPORT.md)和[Stage 2 审计报告](STAGE2_AUDIT_REPORT.md)。

## 可选 AI 建议

扫描和评分默认可直接使用。开启建议时，由服务端管理员复制 `.env.example` 为本地 `.env` 并填写配置。`AI_BASE_URL` 是支持 Chat Completions JSON 模式的 API 根地址，例如以 `/v1` 结尾的地址。`AI_ENABLED` 设置为 `true`，`AI_TIMEOUT_SECONDS` 可在 1 到 60 秒之间配置。

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn repocheck.api:app --host 127.0.0.1 --port 8000 --env-file .env --no-access-log
~~~

扫描完成后点击「生成 AI 建议」。服务端在内存中短期保留评分和有限的脱敏摘要。用户请求携带 `report_id`，模型输入省去仓库名称、文件路径、源码和 README 内容。AI 不可用时可以继续查看规则整改建议。评分细则、数据边界和验证记录见 [Stage 3 交付报告](STAGE3_DELIVERY_REPORT.md)。

## 更新跟踪设计

Stage 1 每次请求扫描一次 GitHub 默认分支快照。后续可按以下方案跟踪更新。

1. 定期以 `git ls-remote --symref <url> HEAD` 获取默认分支和 SHA。与最后成功报告的 SHA 相同且扫描规则和预算版本有效时，直接复用报告。默认分支切换也通过 HEAD 结果发现。
2. 新 SHA 到达后，在能获取两个 Git 树时用 `git diff-tree -r -z` 定位新增、修改及删除。按 Blob ID 和规则版本复用文本检测结果，再按新树的路径重组文件级风险及完整度。路径改变时重新评估文档、示例和文件名规则。缺少对比树、预算配置或规则变更使覆盖不可比较时，对新快照全量扫描。
3. 对报告保存结果实际读取的 `commit_sha`、默认分支、扫描时间、扫描器与规则版本及覆盖状态。发现更新和取得快照之间如有移动，以实际读取的 SHA 标记报告。
4. 访问失败或遇到限流时，尊重上游 `Retry-After` 并指数退避带抖动。继续展示最近成功报告并标记其 SHA、生成时间和过期状态。没有成功报告时展示失败原因，待重试后再生成结果。
