# AI 使用记录

## 项目负责人实际使用反馈

- 负责人以真实千问配置生成建议时，界面回退到规则建议。Codex 在脱敏诊断中定位了思考输出耗尽预算和非法优先级，随后完成通用结构化输出兼容性回归。其他供应商仍以 Mock 验证为准。[真实模型失败与修复](#v101-真实模型兼容性补丁) · [通用兼容性验证](#通用-llm-接口兼容性增强)
- 负责人亲自扫描 `ai-finance-agent` 并查看源文件，发现 BM25 动态取词被报为凭据、用法示例被报为运行依赖，并质疑一处行号。Codex 按原 Git Blob 核对，保存修复前失败证据并复跑实际仓库。负责人根据第一轮结果要求再次优化，已完成最新版本的实际使用验收。[首轮逐条证据](docs/reports/SCANNER_ACCURACY_REPORT.md) · [第二轮风险判定与留出验证](docs/reports/SCANNER_ACCURACY_V2_REPORT.md)

## 分工与评审证据

项目负责人负责确定需求、技术决策与范围，审核验证方案并完成阶段验收。ChatGPT 辅助制定开发计划、审查阶段交付报告并提出独立反例。Codex 负责主要实现、运行测试、验证和修复缺陷，以及部署和交付。下列问题由 ChatGPT 辅助审查提出，经项目负责人审核，由 Codex 在原实现上复现。

### 案例一 · 混有正则的代码行漏掉绝对路径

原实现遇到正则调用会跳过整行。审查用例把正则调用和另一个绝对路径赋值放在同一行，`test_path_beside_regex_is_still_detected` 在修复前得到空风险集合。最小修复把忽略范围限制在已识别调用的第一个带引号参数，同一行其他位置继续检测。回归覆盖同一行真实路径、纯正则和普通 URL，修复后通过。

### 案例二 · GitHub PAT 出现在风险结果的路径字段

原有已知凭据规则未覆盖 GitHub PAT，也未在输出路径中屏蔽该形态。`test_pat_in_tracked_path_is_redacted_in_success_response` 用人工构造的虚假令牌命名文件，修复前在 API 返回的路径字段复现原值。增加专用识别规则并用于路径遮蔽后，测试通过。原始断言输出中的对应值为合成测试数据。

### 案例三 · README 缺少标准标题时漏掉安装和启动说明

原方案依赖标题关键词。`test_readme_instruction_clues[review-example]` 给出没有标准标题、包含实际命令线索的 README，修复前主题列表为空。补充明确命令的内容证据识别，并区分标题和命令线索后通过。启动线索仍是静态证据。

Stage 2 实现提交为 `0ecea882863e33b7821d6244b91d7d506155d253`。 [真实失败输出](docs/stage2-before.txt) · [修复后原始输出](docs/stage2-after.txt) · [测试文件](tests/test_stage2_audit.py) · [审计报告](docs/reports/STAGE2_AUDIT_REPORT.md)

## 实际测试数量

Stage 1 有 32 项测试。Stage 2 新增 50 项审查用例，最初 18 项失败、32 项通过，修复后新增 50 项和全量 82 项均通过。Stage 3 全量 107 项通过。最终阶段 Windows、WSL 和 Docker Python 3.12 的全量套件各为 108 项通过，另执行真实浏览器回归。 [最终交付报告](docs/reports/FINAL_DELIVERY_REPORT.md)

## Stage 4 与 Stage 5 简述

Codex 将同源应用打包为 Compose，验证资源限制、两个公开仓库、失败和部分报告的界面、优先整改提示及发布边界。初次 Compose 启动遇到已有服务占用 8000，保留默认端口并加上可选的本机端口设置，以 18000 完成验证。本次没有项目 `.env`，AI 继续用 Mock 验证结构和失败分支，部署浏览器验证未配置降级。

---


## 使用的工具和范围

Stage 1 使用 OpenAI Codex 编写后端、规则、测试和交付材料，阅读 Git 与 FastAPI 官方文档，并通过命令行执行测试、检查 HTTP 响应和核对 Commit。项目负责人提供需求与阶段边界，独立审查者的验收仍待进行。扫描器本身使用规则和 Git CLI。

## 设计决策和验证

- 裸浅克隆配合 Git 对象读取，验证使用本地构造的 Git 提交，其中包含普通文件、符号链接模式、子模块模式、未提交文件和合成凭据。
- 测试通过模拟 Git 克隆失败与预算中止覆盖清理路径，并通过真实的 Git CLI 检查本地对象枚举和批量读取。
- 通过 ASGI 请求验证校验错误、返回模型、限流和脱敏。通过独立 Uvicorn 进程调用公开仓库，使用 `git ls-remote` 交叉验证 Commit SHA。真实响应和命令见[阶段交付报告](docs/reports/STAGE1_DELIVERY_REPORT.md)。

## Codex 自查发现并修正的问题

| 问题 | 实际证据 | 处理 |
| --- | --- | --- |
| 测试初始化将全部 Git stdout 按 ASCII 解码 | Windows 用户临时路径含中文字符，`git init` 输出引发 `UnicodeDecodeError`。 | 用 `git init -q` 移除初始化提示，保留对实际 SHA 输出的 ASCII 检查。 |
| Windows 默认 Pytest 临时目录受本机权限影响 | 首轮运行在清理 `pytest-current` 时出现 `WinError 5`。 | 测试 fixture 改用独立的 `TemporaryDirectory`，由上下文清理。 |
| 文件预算测试错误假定第一个条目是有效 dotenv 风险 | Windows 和 WSL 都报告 `31 passed, 1 failed`。Git 树最前面的 `.env.example` 符合模板例外规则。 | 分别验证树截断计数，以及禁用结果保留时省略数等于完整扫描的风险数。 |
| 初版脱敏按路径组件检查，部分已知模式可能跨分隔符或藏在文件名片段中 | 静态复核发现 Bearer 允许斜杠，且 `sk-` 规则要求前导边界。 | 路径使用整串检查和更保守的前缀规则，并将带前缀的敏感文件名放入脱敏测试。 |
| WSL 补充验证命令中的临时路径变量经调用层展开为空 | Linux 虚拟环境文件误写到项目根，Windows Pytest 无法访问生成的 `lib64` 链接，新建的全匹配 `.gitignore` 也覆盖了项目版本。 | 移走生成目录、还原 `.gitignore`，通过 WSL `--exec` 和明确的 `/tmp` 路径复跑。 |

以上问题由 Codex 通过运行测试或自查发现。当前尚无项目负责人或独立审查者确认的 AI 错误记录。

## 尚待验证

生产级资源隔离、异常终止后残留临时目录、大型或恶意 Git 对象包、真实限流及特殊编码仓库仍待验证。凭据规则仅匹配有限模式，文档、测试数据和其他含义相近的文本可能触发线索。完整已知限制见[阶段交付报告](docs/reports/STAGE1_DELIVERY_REPORT.md)。

## Stage 2 独立审计记录

外部 ChatGPT 审查者阅读 Stage 1 报告后提出 A01–A08 疑点。项目负责人审核要求并选定反例，包括同一行的 Python 正则与硬编码路径、没有主题标题的 README 和 dotenv 模板变体。Codex 复跑基线、构造合成数据与 Git fixture、执行审查、保存输出、修复已证实的缺陷并复测。这是外部审查、人工审核和 AI 开发执行共同完成的工作。

Stage 1 原有 32 项测试在 Windows 通过。新增测试在业务代码变更前执行，实测 18 项失败、32 项通过。修复后新增 50 项全部通过，Windows 和 WSL 的 82 项全量回归均通过。实现和测试提交为 `0ecea882863e33b7821d6244b91d7d506155d253`。审计范围、原始失败证据和失败节点见 [Stage 2 审计报告](docs/reports/STAGE2_AUDIT_REPORT.md)。

### 代表性真实案例 A04

Stage 1 由 Codex 实现的扫描器先检查整行是否包含正则调用标记。外部 ChatGPT 审查者指出，同一行可能同时包含正则模式和业务路径。项目负责人采用 `pattern = re.compile(r"\d+"); data_dir = "/home/developer/data"` 作为反例。Codex 在 `test_path_beside_regex_is_still_detected` 中加入该例和两个同类控制。修复前返回空集合，预期为三条路径命中。原因是 `Scanner.inspect_text` 把整行交给正则上下文判定，导致独立的路径赋值也被跳过。修复在 `repocheck/rules.py` 中把过滤限制到已识别调用的第一个带引号参数，`repocheck/scanner.py` 对同一行的其他位置继续检查。该反例、纯正则和 URL 控制组、全量回归均通过，提交同上。 [真实修复前输出](docs/stage2-before.txt)

### 其余已验证缺陷

| 疑点与 Stage 1 实现 | 项目负责人采用的场景与修复前结果 | 最小修复及对应测试 |
| --- | --- | --- |
| A03，专用规则使用大写 AKID 后缀且缺少 PAT。通用值字符集有限，规则每行保留第一条，路径遮蔽的已知形态也缺少 PAT。 | 混合 AKID、两类 PAT、四种常见文件的特殊字符密码均漏报。同一行的两条通用匹配只返回 1 条。合成 PAT 文件名出现在成功 JSON 的路径字段。 | `repocheck/rules.py` 扩展有证据支持的形态，增加 `SEC007`，有限解析引号值并检查模板占位，按候选报告且共享路径遮蔽规则。`test_specialized_and_generic_secret_rules`、`test_multiple_credentials_on_one_line`、`test_pat_in_tracked_path_is_redacted_in_success_response` 修复后通过。 |
| A05，README 仅分析标题关键词。 | 给定 README、中文说明、裸命令、Compose 和 Node 示例未识别出主题，统计标题误返安装线索。 | `repocheck/rules.py` 检查明确标题和命令，`repocheck/scanner.py` 与 `repocheck/models.py` 区分标题和命令证据。`test_readme_instruction_clues` 所有参数均通过。 |
| A06，未被专门优先的文件按 Git 树顺序竞争文本名额。 | 20 个排序靠前的 SVG 抢占名额，四个关键文件的内容命中均缺失，状态已正确为 `partial`。 | `repocheck/scanner.py` 保留确定顺序并重排配置、依赖和源码。`test_constrained_scan_prioritizes_config_manifests_and_source` 修复后四个文件均有证据。 |
| A07，模板标记可命中 dotenv 名称的中间部分。 | `.env.example.production` 漏报存在事实。模板内的合成密钥原先可检出。 | `repocheck/rules.py` 与 `repocheck/scanner.py` 只按最后一个独立后缀归类。`test_dotenv_template_marker_is_only_a_suffix` 和 `test_dotenv_template_contents_are_still_scanned` 均通过。 |

A01/A02 两个平台均能直连 GitHub 且没有有效代理配置，真实代理依赖的验证条件不足。A08 的边界控制未证实缺陷。有效代理场景、生产硬配额以及未知凭据格式仍在当前证据范围之外。

## Stage 3 评分、Web 与按需 AI 建议

Codex 负责实现评分、风险汇总、中文 Web 工作台和可选的 AI 建议接口，并执行测试和浏览器验收。评分使用五个固定权重，保留分项贡献和理由。对于未知生态，依赖维度使用标注的中性分。对于部分扫描，评分独立标为暂定，并暂缓计入未覆盖的安全性分值。

前端采用 Vue 3、TypeScript、Vite、Element Plus 和 ECharts。报告展示覆盖范围、文件和线索，风险按严重度和类别筛选。实际运行中首轮类型检查发现模板动态索引触发 `TS7015`，改为有明确参数类型的展示函数后通过。第一次构建出现 533.07 kB 单个 JS chunk 警告，按报告需要异步载入图表后，入口与图表分别为 183.02 kB 和 352.95 kB。Edge 首次加载报告 favicon 404，补上显式图标声明后，新会话控制台为 0 错误、0 警告。这些由 Codex 在实际验证中发现和修复。

应用内的可选模型只接收服务端保存的、短期且限定字段的脱敏摘要。客观评分从扫描结果独立计算。通过 HTTPX Mock 发送结构化请求并测试成功、超时、无效 JSON、超长输出、占用评分字段和凭据回显。没有使用任何真实模型密钥，真实供应商行为仍待验证。浏览器测试使用真实 GitHub 快照、合成 Git fixture 与受控错误响应，并分别标注数据来源。截图由运行中的 Edge 生成。

Windows 和 WSL 全量回归均通过 107 项。代码提交为 `bd3e0f785ca8ba438d6a49632c35d50717babf35`。原有 Stage 2 记录与失败输出保留。 [验证与截图](docs/reports/STAGE3_DELIVERY_REPORT.md)

## v1.0.1 真实模型兼容性补丁

项目负责人提供本地服务商配置并报告界面回退到规则建议。Codex 用 Compose 实扫 `octocat/Hello-World`，复现千问接口返回 HTTP 200、RepoCheck 返回 `ai_invalid_response`。诊断发现默认思考占用了 900 token 输出预算，JSON 被截断。关闭思考后，完整 JSON 中仍出现超出 1–3 范围的整改优先级。

修复仅在 `maas.qianwenaiapi.com` 与 `deepseek-v4.1-flash` 同时匹配时关闭思考，并从现有 Pydantic 模型生成严格 JSON Schema。输出预算、后端字段与敏感内容校验、确定性评分保持原有规则。回归测试覆盖截断、非法优先级以及只有服务商或模型匹配时沿用原请求格式。

修复后真实 AI 建议接口约 6.7 秒返回 HTTP 200，生成 4 条建议，静态评分仍为 68/100。全量 pytest 109 项通过。实测只覆盖上述服务商、模型及仓库，其他模型仍需独立验证。诊断只记录状态、字段和长度信息，密钥与原始响应正文未保存到仓库。[适配实现](repocheck/advice.py) · [回归测试](tests/test_stage3_advice.py)

## 通用 LLM 接口兼容性增强

项目负责人在本地真实运行中发现，原有 Mock 无法反映供应商的推理预算和 JSON 输出行为。Codex 保留上述千问适配，在同一模型和端点内加上三种输出模式。只有供应商明确拒绝当前输出格式或思考参数时才调整请求，总共最多三次并共享超时。检查严格校验时还复现了 Pydantic 整数枚举会将 `true` 和 `1.0` 匹配为优先级 1，补充了输入类型检查和回归用例。

Mock 覆盖格式回退、单个 JSON 代码块、预算截断、无效优先级、思考参数拒绝、认证和额度错误、限流、超时和敏感内容。全量 pytest 146 项通过，Compose 构建含前端类型检查与生产构建。使用项目负责人提供的本地配置再次实扫 `octocat/Hello-World`，千问 `deepseek-v4.1-flash` 在 `auto` 模式、2048 token 预算下返回 HTTP 200，耗时 6.43 秒，生成 5 条建议，静态评分仍为 68/100。其他供应商与模型未实测，回退路径以 Mock 验证为准。[实现](repocheck/advice.py) · [回归测试](tests/test_stage3_advice.py)

## 项目负责人实际使用发现的扫描精度缺陷

项目负责人扫描 `ai-finance-agent` 并查看原始代码，发现 Codex 早期实现把 BM25 的 `raw.strip().lower()` 认作凭据，把迁移脚本用法中的 Windows 路径当作接入风险，并指出测试文件报告位置与本地查看结果不一致。Codex 在基线扫描实际对应的 Blob 中确认两类误判。测试路径位于第 43 行，`finally:` 位于第 50 行。该样本的问题是把故障注入用例当成运行依赖。

Codex 在改动扫描器前记录了专项测试 11 项失败、1 项通过的结果，之后补充有限 Python 语法分析及保守的文本回退。专项 12 项和全量 158 项通过。六个公开仓库以固定提交复扫，记录由负责人反馈引出的样本、Codex 依据原始 Blob 的逐条辅助标注及不确定结果。真实仓库命中精确率单列，测试通过率用于回归。[专项审计报告](docs/reports/SCANNER_ACCURACY_REPORT.md) · [原始反例输出](docs/scanner-accuracy/tests-before.txt)

## 第二轮风险判定验收

项目负责人根据亲自扫描时发现的误报和第一轮报告，暂缓发布并要求区分模式事实与实际处置风险。Codex 逐条复核余下 39 条高、中风险上下文错置与 1 条不确定命中。原不确定配置值与同一 Commit 中明确标注的替换哨兵逐字节一致，历史标注原样保留。

Codex 实现基于明确语境的评分资格，保留专用凭据、路径和脱敏规则及原权重。六个固定 Commit 保留全部 88 个检测事实及两条可处置运行路径。两个留出仓库在冻结规则后核对，均没有高、中风险样本。Windows 和 Docker 各通过 165 项测试。报告分别列出负责人反馈、Codex 基于 Blob 的辅助标注及真实评测的局限。[第二轮审计](docs/reports/SCANNER_ACCURACY_V2_REPORT.md)
