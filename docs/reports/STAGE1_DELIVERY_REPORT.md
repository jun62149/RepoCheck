# RepoCheck Stage 1 交付报告

交付日期为 2026-11-26（北京时间）。实现基线为 `05432b6d65e6fd339a423322af4dc7255f15da58`。

## 1. 完成情况

Stage 1 已交付可独立运行的 FastAPI 后端。它校验并规范化公开 GitHub 链接，浅克隆默认分支，通过 Git 对象扫描指定 Commit，返回项目完整度证据、Windows 脚本、硬编码路径、疑似敏感信息、覆盖计数和状态。README 已包含更新发现、复用与重算、报告 Commit 标记和失败兜底的设计。前端、评分、AI 建议、持久化、更新任务及部署属于后续阶段。

## 2. 项目目录

以下为版本控制中的交付文件。

~~~text
.
├── .gitignore
├── AI_USAGE.md
├── README.md
├── STAGE1_DELIVERY_REPORT.md
├── requirements.txt
├── requirements-dev.txt
├── docs/
│   └── decisions.md
├── repocheck/
│   ├── __init__.py
│   ├── api.py
│   ├── config.py
│   ├── models.py
│   ├── repository.py
│   ├── rules.py
│   └── scanner.py
└── tests/
    ├── conftest.py
    ├── test_api.py
    ├── test_repository.py
    └── test_scanner.py
~~~

## 3. 架构与模块职责

| 模块 | 职责 |
| --- | --- |
| `api.py` | FastAPI 路由、OpenAPI、请求校验错误转换、扫描并发控制 |
| `config.py` | 克隆、扫描、返回结果及并发预算 |
| `models.py` | 仓库与时间、覆盖、完整度、风险、警告和错误的 Pydantic 模型 |
| `repository.py` | 规范化链接、受限 Git 子进程、临时裸库、HEAD 解析及 Git 树和 Blob 读取 |
| `scanner.py` | 按固定 SHA 盘点、选取和解码文件，执行规则并汇总状态 |
| `rules.py` | 完整度名称表、文本模式、示例过滤和输出标签脱敏 |
| `tests/` | 真实本地 Git fixture、无网络 API 请求、Git 获取侧故障注入 |

## 4. 完整规则清单

完整度项输出路径、规则 ID 与类型或标题命中结果。风险项的 `observed` 表示 Commit 中实际观察到的文件存在性，`suspected` 表示需要确认的文本线索。

| 规则 ID | 检查 | 判定和输出 |
| --- | --- | --- |
| `INV001` | README | 识别普通 Blob 的 `README` 及以点、下划线或连字符分隔的变体，忽略大小写。 |
| `INV002` | README 安装、配置、启动提示 | 从 ATX 和 Setext 标题识别中英文关键词，输出 `installation`、`configuration`、`startup`。 |
| `INV003` | 依赖清单与锁文件 | 按下表识别。 |
| `INV004` | 启动入口与编排候选 | Python 的 `main.py`、`app.py`、`manage.py`、`__main__.py`、`asgi.py`、`wsgi.py`，Node 的 `server.js`、`server.ts`、`index.js`、`index.ts`、`app.js`，以及 `main.go`、`main.rs`、`application.java`、`main.java`、`program.cs`、`startup.cs`、`launchsettings.json`、`start.sh`、`run.sh`、`entrypoint.sh`、`Procfile`、`Dockerfile` 和四种 Compose 文件名。 |
| `INV005` | 跨平台启动相关文件 | `Dockerfile`、`compose.yaml`、`compose.yml`、`docker-compose.yml`、`docker-compose.yaml`、`gradlew`、`mvnw`、`Makefile`。 |
| `INV006` | Node 启动脚本键 | 在有效 `package.json` 的 `scripts` 中识别值为非空字符串的 `start`、`dev`、`serve`、`preview`。风险扫描仅查看原始文本，API 返回文件路径和规则 ID。 |
| `WIN001` | Windows 相关扩展名 | `.bat`、`.cmd`、`.ps1`、`.vbs`，类型分别为 batch、command、powershell、vbscript。`observed / low`。需要确认启动路径是否依赖该脚本，PowerShell 脚本也可能使用跨平台运行时。 |
| `PATH001` | Windows 用户目录 | 盘符下的 `Users` 或 `Documents and Settings`，兼容反斜杠及双重转义。 |
| `PATH002` | Windows 盘符绝对路径 | 排除同一处已命中 `PATH001` 的字面量。 |
| `PATH003` | POSIX 用户目录 | `/Users/<段>` 或 `/home/<段>`。 |
| `PATH004` | 其他环境绑定路径 | `/opt`、`/srv`、`/var/lib`、`/var/log`、`/mnt`、`/root`、`/etc`、`/tmp`、`/Volumes`、`/usr/local` 下的路径。 |
| `SEC001` | 疑似 API Key | `sk-` 开头并跟随至少 16 个允许的字符。 |
| `SEC002` | 疑似云凭据 | `AKID`、`AKIA`、`ASIA` 开头并跟随至少 12 个大写字母或数字。 |
| `SEC003` | 疑似 Bearer Token | Bearer 后有至少 12 个允许的令牌字符，过滤部分占位文本。 |
| `SEC004` | 私钥标记 | 识别 PEM 私钥开始标记，包括带算法前缀的标记。 |
| `SEC005` | dotenv 文件入库 | 普通 `.env` 或 `.env.*`，排除名称中包含 example、sample、template 或 dist 模板标记的文件。`observed / medium`。 |
| `SEC006` | 疑似硬编码凭据赋值 | 匹配 API key、access key/token、secret key/token、client secret、auth token、token、password、passwd、private key 等字段的常见赋值，支持分隔符和可选引号，值至少 8 个允许字符，并过滤部分占位符。 |

| `INV003` 生态 | 识别范围 |
| --- | --- |
| Python | `pyproject.toml`、`Pipfile`、`setup.py`、`setup.cfg`、`poetry.lock`、`uv.lock`、`requirements*.txt` / `.in`（带分隔符的变体） |
| Node 及 JS | `package.json`、`package-lock.json`、`pnpm-lock.yaml`、`yarn.lock`、`deno.json`、`deno.jsonc` |
| Java | `pom.xml`、`build.gradle`、`build.gradle.kts` |
| Go | `go.mod`、`go.sum` |
| Rust | `Cargo.toml`、`Cargo.lock` |
| .NET | `Directory.Packages.props`、`packages.config`、`packages.lock.json`、`*.csproj`、`*.fsproj`、`*.vbproj` |
| 额外生态 | Ruby 的 `Gemfile` 和 PHP 的 `composer.json` |

`PATH001–004` 默认 `suspected / medium`，README、文档后缀和已知示例语境降为 `info`。模式使用前导边界减少 URL 路径误报，并跳过带 `re.compile`、`re.match`、`re.search` 或 `new RegExp` 的明显正则行。`SEC001–004` 和 `SEC006` 为 `suspected / high`。所有文本证据使用固定脱敏提示，每行同一规则最多一条。

## 5. 仓库获取与安全实现

- `normalize_url` 只接受 GitHub HTTPS 仓库根地址。用户信息、非指定主机、端口、查询、片段、子路径、本机文件协议及 SSH 都在调用 Git 前拒绝。Git 命令使用参数数组，限制 Git 协议为 HTTPS，关闭 HTTP 重定向并启用 TLS 验证。
- Git 子进程清除继承的 `GIT_*`、`GCM_*` 与代理环境变量，隔离 HOME、全局和系统 Git 配置，关闭凭据助手和交互提示。裸克隆使用 `--depth=1 --single-branch --no-tags --no-recurse-submodules --template=`，禁用 hooks 和自动维护，启用 fetch 对象检查。
- `rev-parse --verify HEAD^{commit}` 取得实际 SHA，`ls-tree -rlz --full-tree` 枚举该 SHA，`cat-file --batch` 按对象 ID 读取匹配模式的普通 Blob。目标仓库文件名只进入盘点与报告。无工作树检出、目标依赖安装或目标脚本执行。模式 `120000` 和 `160000` 分别记为符号链接与子模块跳过项。
- 每次克隆进入独立临时目录，上下文退出清理。克隆每 0.1 秒检查目录和时间预算，正常结束再检查一次目录大小。中止通过 Windows `taskkill /T /F` 或 POSIX 进程组终止，必要时直接结束父进程。Git 的 stderr 在应用中丢弃，错误响应使用固定消息。
- 克隆预算 45 秒与 128 MiB 软阈值，后续扫描另有 20 秒。树输出最多 8 MiB、盘点至多 10,000 个条目。文本候选至多 2,000 文件，单文件最多 256 KiB，累计最多 16 MiB。扫描行最多 8,192 字符。每种风险最多保留 500 条，每个完整度列表最多保留 100 项。
- 文件按 BOM、UTF-8 解码、NUL、控制字符和部分二进制签名判断适合扫描的文本。编码无法识别会报告跳过并返回 `partial`。输出不包含匹配到的行、原始路径字面量或密钥值。能识别为含凭据的文件路径、owner 或仓库名会遮蔽。源码只用于当前扫描，裸库在临时目录中保留至上下文退出。

## 6. API 与真实响应

| 方法及路径 | 响应 |
| --- | --- |
| `GET /health` | API 存活。实测 HTTP 200 和 `{"status":"ok"}`。 |
| `POST /api/v1/scans` | JSON 请求 `{"url":"https://github.com/octocat/Hello-World.git"}`。同步返回 `ScanResult`。 |
| `GET /docs` 与 `GET /openapi.json` | Swagger UI 和 OpenAPI 定义。实测均为 HTTP 200。 |

正常完成和可用的部分结果为 HTTP 200。获取或树体积超预算为 413，非法输入为 422，两个扫描槽皆满为 429，GitHub 或对象读取失败为 502，Git 不可用为 503，获取或有效覆盖前扫描超时为 504。覆盖后的读取失败会保留已取得的证据，详情写入 `warnings`。

下列字段摘自最终代码扫描本地真实 Git fixture 的 HTTP 200 ASGI 响应。凭据为测试合成数据。为便于阅读，省略其余字段。

~~~json
{
  "status": "partial",
  "coverage": {
    "entries_seen": 23,
    "regular_files_seen": 21,
    "files_read": 21,
    "text_files_scanned": 19,
    "bytes_read": 681,
    "tree_complete": true,
    "skipped": {"submodule": 1, "symlink": 1, "binary": 1, "unsupported_encoding": 1}
  },
  "findings": [
    {"rule_id": "SEC005", "path": ".env.production", "line": null, "certainty": "observed", "severity": "medium", "evidence": "Tracked dotenv file"},
    {"rule_id": "PATH001", "path": "app.py", "line": 1, "certainty": "suspected", "severity": "medium", "evidence": "Windows user-directory absolute path: [REDACTED]"},
    {"rule_id": "SEC001", "path": "app.py", "line": 5, "certainty": "suspected", "severity": "high", "evidence": "Key with sk- prefix: [REDACTED]"}
  ]
}
~~~

最终代码收到 `{"url":"file:///tmp/repo"}` 时的真实 HTTP 422 响应字段摘录如下。

~~~json
{
  "status": "failed",
  "repository": null,
  "commit_sha": null,
  "error": {"code": "invalid_repository_url", "message": "Use a GitHub HTTPS repository root URL."}
}
~~~

## 7. 测试命令与结果

| 环境与命令 | 实测结果 |
| --- | --- |
| Windows，Python 3.12.7，Git 2.55.0.windows.5。`.\.venv\Scripts\python.exe -m pytest -q` | `32 passed in 5.02s` |
| Windows。`.\.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| WSL Ubuntu，Python 3.14.4，Git 2.53.0。`wsl -d Ubuntu --exec /tmp/repocheck-stage1-venv/bin/python -m pytest -q tests` | `32 passed in 0.96s` |

自动化套件用真实本地 Git 对象验证六种生态盘点、四种 Windows 脚本、规则定位、秘密脱敏、二进制和符号链接排除、预算和部分结果。测试模拟克隆失败、过限与缺少 Git。ASGI 请求验证成功、失败、参数校验、限流、OpenAPI 和响应脱敏。Linux 补测使用本机现有 Python 3.14，Python 3.12 的 Linux 部署组合仍待验证。

## 8. 真实网络端到端验证

在 Windows 用 Python 3.12 启动 Uvicorn 后，通过实际 HTTP 请求扫描 `octocat/Hello-World`。首轮获 HTTP 200，`status=completed`，扫描 1 个普通文本文件及 13 字节，识别 `README`，三个标题类别均未命中，风险数组为空。`git ls-remote https://github.com/octocat/Hello-World.git HEAD` 独立返回相同 SHA `7fd1a60b01f91b314f59955a4e4d4e80d8edf11d`。 [公开仓库](https://github.com/octocat/Hello-World)

~~~json
{
  "status": "completed",
  "repository": {"url": "https://github.com/octocat/Hello-World", "owner": "octocat", "name": "Hello-World"},
  "commit_sha": "7fd1a60b01f91b314f59955a4e4d4e80d8edf11d",
  "coverage": {"entries_seen": 1, "regular_files_seen": 1, "files_read": 1, "text_files_scanned": 1, "bytes_read": 13, "tree_complete": true, "skipped": {}},
  "findings": []
}
~~~

以上为早期真实响应中与最终模型相同的字段。最终代码的 Windows 复测分别返回 HTTP 504 `clone_timeout` 和 HTTP 502 `clone_failed`，WSL 真实 GitHub 克隆也触发超时。独立 `git ls-remote` 复测出现连接重置，隔离配置下的诊断克隆也报告无法连接 `github.com:443`。最终代码在本地 fixture 上通过完整数据流验证，公开 GitHub 成功响应仍需在连接稳定时复测。

Windows 另以 `Limits(clone_seconds=0)` 启动真实 Git CLI 并立即进入限时分支。实测返回 `504 clone_timeout`，对比调用前后同类临时目录列表一致。

## 9. 已知限制与尚待验证项

- 支持当前默认分支快照和 SHA-1 Git 对象 ID。GitHub 重命名或转移旧 URL 遇到重定向会失败。Git LFS 只看到指针，非默认分支、提交历史、子模块和符号链接不在覆盖范围。
- 没有语义分析。README 标题命中只代表存在说明线索，依赖清单与候选入口可能位于示例、测试或不活跃模块。报告不能验证说明足以启动应用或推导实际兼容平台。
- 路径与凭据识别均为启发式。短令牌、分段拼接、编码或加密值、未知凭据格式、部分 UNC 路径和非常规文本编码可能漏检。文档示例和测试值也可能被命中。输出路径只对已知凭据形态脱敏，任意编码或无可识别形态的敏感文件名超出当前识别范围。
- 轮询阈值不能作为硬磁盘配额。主机异常断电或进程被强制杀死可能留下临时裸库。尚无容器级配额、独立出站防火墙或大包压力验证。API 的 256 字符限制作用于 URL 字段，HTTP 请求体限制需由部署入口提供。并发上限按进程生效。
- GitHub 真实限流、对抗性对象包、确切的生产网络配置及 Windows 异常中止后的孤儿进程均未全面验证。Git 退出错误归为结构化 502，应用端不依赖上游原始错误文本。

## 10. 技术决策

- 采用 Git CLI 的裸克隆和固定 SHA 对象读取，减少路径逃逸、工作树过滤器触发和平台文件名差异带来的处理成本。 [Git clone 官方文档](https://git-scm.com/docs/git-clone)
- Stage 1 采用同步路由与进程内信号量以保持操作可审查。响应结构统一使用 Pydantic 模型，校验失败拦截器避免请求原文进入错误响应。 [FastAPI 错误处理](https://fastapi.tiangolo.com/tutorial/handling-errors/)
- 将盘点、文本规则、覆盖和风险保留在各自字段中，后续可按规则 ID 使用，Stage 1 的结果依赖 Git 提交和可重复的静态规则。细节见[开发决策](../decisions.md)。

## 11. Git 状态与提交

本地分支 `main`，实现基线 `05432b6d65e6fd339a423322af4dc7255f15da58`。实现提交完成后工作树干净，`git remote -v` 为空。这份报告单独提交，报告提交的父提交即实现基线。使用 `git log -2 --oneline` 和 `git rev-parse HEAD` 核对提交，使用 `git status --porcelain` 核对工作区。

## 12. 独立审查重点

| 文件与函数 | 建议核对 |
| --- | --- |
| `repocheck/repository.py` 的 `normalize_url`、`git_environment` | URL allowlist，继承配置、协议与重定向控制 |
| 同文件的 `GitRepository.clone`、`_stop_process_tree`、`acquire_repository` | 超时、磁盘采样、进程终止和临时目录生命周期 |
| 同文件的 `GitRepository.tree`、`parse_tree`、`GitRepository.blobs` | 输出限制、NUL 分隔、对象模式和 Git 批量协议校验 |
| `repocheck/scanner.py` 的 `Scanner.candidates`、`Scanner.read_files`、`Scanner.inspect_text` | 元数据与内容覆盖、文件选择、二进制、边界计数和上下文误报 |
| `repocheck/rules.py` 的 `SECRET_RULES`、`secret_matches`、`public_label` | 模式覆盖、路径展示和密钥脱敏 |
| `repocheck/scanner.py` 的 `scan_repository` 与 `repocheck/api.py` 的 `scan`、`invalid_request` | 部分结果、状态码、并发释放、输入省略 |
| `tests/conftest.py`、`tests/test_scanner.py` | 实际 fixture 的 Git 提交语义、覆盖计数和断言 |

## 13. AI 使用

使用 OpenAI Codex 实现并验证 Stage 1。测试中的 Windows 初始化输出解码、Pytest 目录权限、文件预算断言和脱敏边界问题由 Codex 自查发现并修正。发生的 WSL 验证工具操作问题及处置也已记录。独立人工验收仍待进行。完整记录见 [AI_USAGE.md](../../AI_USAGE.md)。
