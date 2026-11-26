# RepoCheck Stage 2 独立审计与修复报告

交付日期为 2026-11-26（北京时间）。Stage 1 实现基线为 `05432b6d65e6fd339a423322af4dc7255f15da58`，审计起点是包含 Stage 1 报告的 `922a4e4158f73253ae990bbde97b50d1a238409c`。工作目录为 `C:\docm\projects\RepoCheck`，起始分支 `main`，工作树干净。

## 审计顺序和结果

先在审计起点复跑现有测试，然后阅读源代码，新增独立反例和旁路控制。运行反例前，`git diff --exit-code 922a4e4 -- repocheck tests/conftest.py tests/test_api.py tests/test_repository.py tests/test_scanner.py` 返回 0。保存真实失败输出后才修改业务实现，Stage 1 原有测试文件保持原样。新增测试中 Python 外层字符串的反斜杠转义产生了一条 `SyntaxWarning`，保存原输出后以等价方式转义，传给被扫描 fixture 的字节和断言相同。

| 步骤 | 环境和实际命令 | 结果 |
| --- | --- | --- |
| Stage 1 原有测试复跑 | Windows / Python 3.12.7，`.\.venv\Scripts\python.exe -m pytest -q` | `32 passed in 4.69s` |
| 新增反例，修复前 | Windows，`.\.venv\Scripts\python.exe -m pytest -q --tb=line tests/test_stage2_audit.py` | 退出码 1，`18 failed, 32 passed, 1 warning in 5.43s` |
| 新增反例，修复后 | Windows，同一命令 | 退出码 0，`50 passed in 5.15s` |
| 全量回归 | Windows，`.\.venv\Scripts\python.exe -m pytest -q` | `82 passed in 9.07s` |
| 全量回归 | WSL Ubuntu / Python 3.14.4，`wsl -d Ubuntu --cd /mnt/c/docm/projects/RepoCheck --exec /tmp/repocheck-stage1-venv/bin/python -m pytest -q` | `82 passed in 1.41s` |

原始故障输出按字节保存，SHA-256 为 `494b365c1c34ce1a0a8ab1303bd6d4077e3262e1e6b19a83090b4bf409ed8668`。失败时的 Pytest 断言展开含一个人工构造的测试令牌，另外两份回归输出没有显示测试凭据。 [修复前原始输出](../stage2-before.txt) · [修复后新增测试](../stage2-after.txt) · [Windows 全量回归](../stage2-regression.txt)

## A01–A08 审查结论

状态描述当前证据对具体疑点的支持程度。`confirmed` 表示反例已证实缺陷，并在下文对应修复。`not_confirmed` 表示本次验证未复现疑点。`blocked` 表示缺少验证条件。

| 审查项 | 状态 | 依据 |
| --- | --- | --- |
| A01 真实 GitHub 获取 | `not_confirmed` | Windows 和 WSL 上的普通及隔离 `ls-remote` 均成功，真实克隆和扫描均完成。Stage 1 记录的间歇性失败本次未重现。 |
| A02 代理变量导致失败 | `not_confirmed` | 两个环境都没有已配置的代理环境变量及生效的 Git HTTP 代理。清理代理变量在本机没有改变环境。合成配置测试确认 Git 仍会丢弃继承值，并忽略请求中的代理字段。 |
| A02 仅可通过管理员代理出网 | `blocked` | 当前环境没有可用于对照的受信代理或已知必须使用代理的网络。未引入新的代理配置入口。 |
| A03 凭据识别和响应脱敏 | `confirmed` | AKID 混合大小写、两类 GitHub PAT、带标点的通用赋值和同规则多值漏检。已知格式的 PAT 出现在返回的路径中。错误请求和测试日志未见原值。 |
| A04 路径过滤 | `confirmed` | Python 与 JavaScript 的三条混合行都没返回本应识别的路径。普通 URL、纯正则、转义路径、文档和代码严重程度的控制组通过。 |
| A05 README 线索 | `confirmed` | 五个无命令标题的说明或命令样例漏检，统计标题被误判为安装线索。空标题、普通介绍的既有行为符合线索语义。 |
| A06 覆盖与预算 | `confirmed` | 20 个按树顺序靠前的 SVG 消耗了关键文件的文本名额。已复现的文件数、单文件大小、长行和风险上限均正确标记 `partial`，确定性测试通过。 |
| A07 dotenv 模板分类 | `confirmed` | `.env.example.production` 被当作模板，漏报文件存在事实。真正的模板内容仍会扫描并报告疑似值，该分支通过。 |
| A08 安全与资源边界 | `not_confirmed` | 特殊 URL 无法到达克隆，TLS、协议和 Git 环境约束保留。非普通对象未进 Blob 读取。协议异常保留部分结果，克隆中止清理且 API 并发槽释放。磁盘限制是软阈值。 |

## 缺陷和最小修复

| 疑点 | 新增反例及修复前结果 | 原因和修复 |
| --- | --- | --- |
| A03，规则范围 | `test_specialized_and_generic_secret_rules` 的 `akid-mixed-case`、`classic-pat`、`fine-grained-pat` 与四种 `*-special-value` 共 7 项失败。实际缺少 `SEC002`、`SEC007` 或 `SEC006`。 | [rules.py](../../repocheck/rules.py#L96) 将 AKID 的后缀扩展为混合大小写，保持 AKIA/ASIA 既有形态，新增两类 PAT 的 `SEC007`。`SEC006` 读取引号包围值或单个未引号值，接受常见特殊字符，并排除常见的模板引用和遮蔽值。 |
| A03，同一行及文件路径 | `test_multiple_credentials_on_one_line` 预期 2 条通用匹配，实际 1 条。`test_pat_in_tracked_path_is_redacted_in_success_response` 断言发现合成 PAT 出现在 JSON 的 `path`。 | [secret_matches 和 public_label](../../repocheck/rules.py#L143) 移除同规则每行第一次匹配后的退出，同一行各候选分别返回。报告证据保留固定提示，PAT 专用形态也用于路径、仓库 owner 和名称的遮蔽。 |
| A04，同一行 | `test_path_beside_regex_is_still_detected` 实际空集合，缺少三条预期证据。一个输入为 `pattern = re.compile(r"\d+"); data_dir = "/home/developer/data"`。 | [path_matches](../../repocheck/rules.py#L162) 只排除已识别调用的第一个带引号模式参数，照常检查同一行的其余部分。 |
| A05，无标题命令及误报 | `test_readme_instruction_clues` 的 `review-example`、`chinese-prose`、`commands-only`、`compose`、`node` 返回空线索。`irrelevant-keywords` 误返 `['installation']`。 | [readme_evidence](../../repocheck/rules.py#L71) 使用明确标题短语和行首命令模式，涵盖 Python、Node、Docker Compose 等样例。`sections` 保留主题列表，新增 `section_evidence` 记录每个主题的 `heading` 或 `command` 证据。 |
| A06，文本获取优先级 | `test_constrained_scan_prioritizes_config_manifests_and_source` 两次结果一致且均 `partial`，但四个关键文件的文本证据全缺。 | [Scanner.candidates](../../repocheck/scanner.py#L102) 先读 dotenv，再读已盘点 README、启动和跨平台文件，然后按已识别配置、依赖清单和源码排序。常见示例、构建或依赖目录降优先级，同级保持 Git 树顺序。既有预算和覆盖告警继续生效。 |
| A07，模板标记 | `test_dotenv_template_marker_is_only_a_suffix` 缺少 `.env.example.production`。 | [DOTENV_TEMPLATE](../../repocheck/rules.py#L6) 要求 dotenv 名称以独立的模板标记结尾。`.env.example`、`.env.sample`、`.env.template`、`.env.dist` 和 `.env.production.example` 作为模板。`.env`、`.env.local`、`.env.production` 和 `.env.example.production` 返回 `SEC005`。 |

关键失败行原样摘录如下。完整输出附对应 pytest 节点、断言和汇总。

~~~text
E   AssertionError: assert 'SEC002' in set()
E   AssertionError: assert 'SEC007' in set()
E   AssertionError: assert 'SEC006' in set()
E   assert 1 == 2
E   AssertionError: Synthetic value appeared in a public output
E   AssertionError: assert [] == ['installation', 'startup']
E   AssertionError: assert ['installation'] == []
~~~

## 已通过的控制组和 A08 边界

- A03 的 `test_secret_placeholders_are_ignored`、`test_sensitive_error_input_is_not_echoed_or_logged`，以及裸 `sk-`、AKIA/ASIA、Bearer 和 PEM 参数，在修复前后均通过。日志检查覆盖实际 ASGI 请求的测试日志。
- A04 的 `test_path_false_positive_controls_and_escaped_literals` 验证 HTTPS URL、Python 原始 Windows 字符串、JSON 反斜杠、macOS 和 Linux 路径，以及文档 `info` 与业务代码 `medium`。A05 的 `headings-are-hints` 和 `description-only` 验证旧合同。
- A06 的 `test_partial_status_reports_each_applied_limit` 同时验证 `file_size_limit`、`text_candidate_limit`、`line_limit` 和 `finding_limit` 的计数和警告。原用例 `test_scan_budgets` 另覆盖树条目上限与累计字节限制。A07 的 `test_dotenv_template_contents_are_still_scanned` 确认真正的模板仍报告文本匹配。
- A08 的 `test_unapproved_urls_never_reach_clone` 拦截末尾点主机、Unicode 同形字符、编码路径、代理查询、反斜杠、NUL 和回环地址。`test_git_environment_and_request_proxy_are_isolated` 以合成代理和 Git 配置注入验证有效子进程命令，应用仍要求 HTTPS、开启 TLS 校验及禁用重定向。 [Git config 官方文档](https://git-scm.com/docs/git-config)
- A08 的 `test_nonregular_objects_never_reach_blob_reader`、`test_bad_blob_packet_returns_partial_with_fixed_warning`、`test_scan_slot_is_released_on_exception` 和 `test_abort_cleans_clone_directory_and_rejects_sampled_overshoot` 覆盖对象类型、损坏响应、错误脱敏、异常后并发恢复和模拟的超时或磁盘越限。
- 实际 Windows 克隆用 `Limits(clone_seconds=0)` 返回 `504 clone_timeout`，捕获到的那个独立临时工作区已清理。同轮将额度设为 12 秒，获得 `200 completed`，并再次核对该次分配的临时工作区已清理。
- Git 的 `_disk_usage` 统计文件逻辑长度，约每 100 毫秒采样并在 Git 退出后复查。超过阈值触发拒收和清理。采样间隔允许短暂越限，文件系统可在进程采样前遇到空间压力。真正的硬配额会在分配或写入时由存储层执行，Stage 2 未使用这类配额。 [软限制实现](../../repocheck/repository.py#L90) · [克隆监控](../../repocheck/repository.py#L139)

## 真实 GitHub 网络验证

审计起点用普通 Git 配置和 RepoCheck 隔离配置分别执行对相同地址的 `git ls-remote https://github.com/octocat/Hello-World.git HEAD`。普通探测保留本机配置，显式关闭凭据助手和重定向、启用 TLS 校验，并核对 Git 未重写目的地址。诊断输出只写状态和 Commit SHA。

| 平台 | 普通 Git | 隔离 Git | 真实浅克隆及扫描 |
| --- | --- | --- | --- |
| Windows / Git 2.55.0.windows.5 | 1.72 秒，成功 | 1.55 秒，成功 | `200 completed`，扫描 1 个文本文件 |
| WSL Ubuntu / Git 2.53.0 | 1.95 秒，成功 | 1.59 秒，成功 | `200 completed`，扫描 1 个文本文件 |

以上各成功操作返回同一 SHA `7fd1a60b01f91b314f59955a4e4d4e80d8edf11d`。两个系统的代理变量和匹配的 Git 代理配置均为空，所以去掉这些变量的对照命令与原命令相同。Windows 初次使用系统临时目录集合做并发前后比较时出现额外条目，随后串行跟踪精确的目录对象，并在最终 HTTP 测试中给服务分配独占临时根，两项均确认相应目录已清理。 [Windows 原始探测](../stage2-network-windows.txt) · [WSL 原始探测](../stage2-network-wsl.txt)

最终代码在 Windows 独立启动 Uvicorn，实际请求 `POST /api/v1/scans` 返回 HTTP 200、`completed`、同一 SHA、1 个文本文件及 13 字节。README 的 `sections` 为 `[]`，`section_evidence` 为 `{}`，无错误且专用临时根为空。 [HTTP 实测输出](../stage2-network-http-after.txt)

当组织网络要求通过出站代理才能访问 GitHub 时，管理员提供的受信代理配置有合理用途。该假设在本环境缺少可验证条件。若以后验证成立，可只接受服务端配置的代理，约束代理出站目的地为 GitHub，保留 GitHub 白名单、TLS 校验及凭据处理边界。当前代码没有因本地连接结果改变代理隔离策略。 [GitHub 仓库](https://github.com/octocat/Hello-World)

## AI 使用、当前限制和 Git

- `AI_USAGE.md` 记录了三方角色、真实反例、修复依据、测试输出和实现提交。外部 ChatGPT 审查者提出疑点，项目负责人审核并交给 Codex，Codex 实现测试、复现和修复。 [AI 使用记录](../../AI_USAGE.md)
- 凭据检测仍是模式匹配。短值、分段、编码、加密、摘要或未知格式可能漏报。命中无需也没有联网验证。绝对路径和 README 命令均为静态线索，跨行和复杂表达式仍有盲区。 [GitHub PAT 类型](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/about-authentication-to-github#githubs-token-formats)
- 优先级只作用于树预算内已看到的对象，资源耗尽或 I/O 失败仍可导致覆盖不完整。相同 Git Commit 和配置的确定性通过测试，比较时排除时间字段且没有运行时超时。生产磁盘硬配额和强制杀死服务进程后的清理由部署决定。
- 实现及新增测试提交 `0ecea882863e33b7821d6244b91d7d506155d253`，其父提交为 `922a4e4`。本报告、AI 记录和原始证据随后单独提交。以 `git log -2 --oneline`、`git status --porcelain`、`git remote -v` 核对交付，最终工作树干净且无远程配置。
