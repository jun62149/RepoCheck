# AI 使用记录

## 使用的工具和范围

Stage 1 使用 OpenAI Codex 编写后端、规则、测试和交付材料，阅读 Git 与 FastAPI 官方文档，并通过命令行执行测试、检查 HTTP 响应和核对 Commit。项目负责人提供需求与阶段边界，独立审查者的验收仍待进行。扫描器本身使用规则和 Git CLI。

## 设计决策和验证

- 裸浅克隆配合 Git 对象读取，验证使用本地构造的 Git 提交，其中包含普通文件、符号链接模式、子模块模式、未提交文件和合成凭据。
- 测试通过模拟 Git 克隆失败与预算中止覆盖清理路径，并通过真实的 Git CLI 检查本地对象枚举和批量读取。
- 通过 ASGI 请求验证校验错误、返回模型、限流和脱敏。通过独立 Uvicorn 进程调用公开仓库，使用 `git ls-remote` 交叉验证 Commit SHA。真实响应和命令见[阶段交付报告](STAGE1_DELIVERY_REPORT.md)。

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

生产级资源隔离、异常终止后残留临时目录、大型或恶意 Git 对象包、真实限流及特殊编码仓库仍待验证。凭据规则仅匹配有限模式，文档、测试数据和其他含义相近的文本可能触发线索。完整已知限制见[阶段交付报告](STAGE1_DELIVERY_REPORT.md)。
