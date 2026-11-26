export const severityLabels = { high: '高风险', medium: '中风险', low: '低风险', info: '信息' }
export const categoryLabels = { sensitive_information: '敏感信息', hardcoded_path: '硬编码路径', windows_script: 'Windows 脚本' }
export const gradeLabels = { good: '接入条件良好', basic: '基本具备接入条件', improve: '需要部分整改', priority: '建议优先整改', provisional: '暂定评分' }
export const topicLabels = { installation: '安装', configuration: '配置', startup: '启动' }
export const ecosystems: Record<string, string> = {
  python: 'Python', node: 'Node.js', java: 'Java', dotnet: '.NET', go: 'Go', rust: 'Rust', ruby: 'Ruby', php: 'PHP',
  node_package_script: 'Node.js 脚本', posix_shell: 'POSIX Shell', container: '容器入口', compose: 'Compose',
  gradle_wrapper: 'Gradle Wrapper', maven_wrapper: 'Maven Wrapper', procfile: 'Procfile', make: 'Make',
}
export const notices: Record<string, string> = {
  invalid_repository_url: '请输入 GitHub 仓库根地址，例如 https://github.com/octocat/Hello-World。',
  invalid_request: '请输入有效的仓库链接。',
  git_unavailable: '扫描服务暂不可用，服务端缺少 Git。',
  scan_slots_busy: '扫描任务已满，请稍后重试。',
  clone_failed: '仓库克隆失败，请检查仓库是否公开，以及 GitHub 网络是否可达。',
  clone_timeout: '连接 GitHub 或下载仓库超时，请稍后重试。',
  clone_size_limit: '仓库超过克隆存储预算。可改用更小的仓库。',
  commit_unavailable: '默认分支上没有可读取的 Git Commit。',
  object_read_failed: 'Git 对象读取未完成。',
  repository_read_failed: '临时 Git 仓库处理未完成。',
  tree_read_failed: 'Git 树读取失败。',
  tree_size_limit: 'Git 树元数据超过预算。',
  scan_timeout: '达到扫描时间预算。',
  tree_entry_limit: 'Git 树条目达到上限',
  symlink: '符号链接，未跟随目标',
  submodule: 'Git 子模块，未初始化',
  unsupported_entry: '不支持的 Git 树条目',
  file_size_limit: '超过单文件尺寸上限',
  text_candidate_limit: '超过文本候选文件上限',
  total_bytes_limit: '超过累计读取字节预算',
  binary: '二进制文件',
  unsupported_encoding: '无法识别文本编码',
  python_context_unavailable: '部分 Python 文件使用文本回退，缺少语法上下文。',
  line_limit: '超长行，已跳过',
  finding_limit: '风险结果达到上限，已截断',
  inventory_limit: '文件清单达到上限，已截断',
  ai_unconfigured: 'AI 未配置或未启用。下方仍提供规则整改建议。',
  ai_invalid_config: 'AI 配置无效，请检查输出模式、思考设置、Token 上限和超时。',
  ai_bad_base_url: '请检查 AI_BASE_URL 是否为供应商的 Chat Completions API 根地址。',
  ai_auth_failed: 'AI 服务认证失败，请检查 API Key 及其权限。',
  ai_billing_required: 'AI 服务额度不足，请检查账户余额和配额。',
  ai_model_not_found: 'AI 模型不可用，请核对 AI_MODEL 及账户的模型访问权限。',
  ai_response_mode_unsupported: '供应商不支持当前输出模式，请检查 AI_RESPONSE_MODE。',
  ai_thinking_unsupported: '供应商不支持思考模式参数，请检查 AI_ENABLE_THINKING。',
  ai_truncated: '模型用完了输出 Token。请检查思考设置或提高 AI_MAX_TOKENS。',
  ai_timeout: 'AI 服务超时。可以重试或查看规则建议。',
  ai_rate_limited: 'AI 供应商正在限流，请稍后重试。',
  ai_network_error: '无法连接 AI 供应商，请检查网络和 API 地址。',
  ai_invalid_response: 'AI 返回格式不符合要求。请参考规则整改建议。',
  ai_upstream_error: 'AI 服务暂不可用。请参考规则整改建议。',
  ai_busy: 'AI 请求已满，请稍后重试。',
  report_expired: 'AI 所需的报告快照已过期，请重新体检。',
}
export const githubRoot = /^https:\/\/github\.com\/([A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)\/([A-Za-z0-9_.-]{1,104})\/?$/i
export function validRepository(value: string): boolean {
  const parts = githubRoot.exec(value)
  return !!parts && !parts[1].includes('--') && !['', '.', '..'].includes(parts[2].replace(/\.git$/i, ''))
    && parts[2].replace(/\.git$/i, '').length <= 100
}

export function formatTime(value: string): string {
  return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', dateStyle: 'medium', timeStyle: 'medium' })
    .format(new Date(value)) + ' GMT+08:00'
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KiB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MiB'
}
