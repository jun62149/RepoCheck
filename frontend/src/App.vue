<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { ElAlert, ElButton, ElInput } from 'element-plus'
import { Connection, DataAnalysis, DocumentChecked, Files, Link, Search, Warning } from '@element-plus/icons-vue'
import EvidencePanel from './EvidencePanel.vue'
import RiskPanel from './RiskPanel.vue'
import { formatBytes, formatTime, notices, validRepository } from './presentation'
import type { Advice, Notice, ScanReport } from './types'

const ScorePanel = defineAsyncComponent(() => import('./ScorePanel.vue'))
const example = 'https://github.com/octocat/Hello-World'
const url = ref('')
const report = ref<ScanReport | null>(null)
const scanning = ref(false)
const invalid = ref('')
const scanError = ref('')
const advice = ref<Advice | null>(null)
const adviceError = ref('')
const advising = ref(false)
const adviceRequest = ref<AbortController | null>(null)
const copyStatus = ref('')
let copyTimer: ReturnType<typeof setTimeout> | undefined

const name = computed(() => report.value?.repository ? report.value.repository.owner + ' / ' + report.value.repository.name : '')
const link = computed(() => {
  const value = report.value?.repository?.url
  return value && validRepository(value) ? value : null
})
const highCredentials = computed(() => report.value?.findings.some(
  item => item.category === 'sensitive_information' && item.severity === 'high',
) ?? false)
const skipList = computed(() => Object.entries(report.value?.coverage.skipped ?? {}))
const warnings = computed(() => report.value?.warnings.filter(warning =>
  !(warning.code in (report.value?.coverage.skipped ?? {})),
) ?? [])

async function scan() {
  if (scanning.value) return
  const value = url.value.trim()
  invalid.value = validRepository(value) ? '' : '请输入公开 GitHub 仓库的根地址。'
  if (invalid.value) return

  scanning.value = true
  scanError.value = ''
  report.value = null
  advice.value = null
  adviceError.value = ''
  adviceRequest.value?.abort()
  adviceRequest.value = null
  advising.value = false
  copyStatus.value = ''
  try {
    const response = await fetch('/api/v1/scans', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: value }),
      signal: AbortSignal.timeout(75000),
    })
    const data: ScanReport = await response.json()
    if (!response.ok || data.status === 'failed') {
      scanError.value = notices[data.error?.code ?? ''] ?? '扫描服务暂不可用，请稍后重试。'
      return
    }
    report.value = data
  } catch {
    scanError.value = '无法连接扫描服务，请确认后端已启动，再重试。'
  } finally {
    scanning.value = false
  }
}

async function askAdvice() {
  const id = report.value?.report_id
  if (!id || advising.value) return
  advising.value = true
  advice.value = null
  adviceError.value = ''
  const controller = new AbortController()
  adviceRequest.value = controller
  try {
    const response = await fetch('/api/v1/advice', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ report_id: id }),
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(65000)]),
    })
    const result: { advice: Advice | null; error: Notice | null } = await response.json()
    if (adviceRequest.value !== controller) return
    if (response.ok && result.advice) advice.value = result.advice
    else adviceError.value = notices[result.error?.code ?? ''] ?? 'AI 建议暂不可用，请参考规则整改建议。'
  } catch {
    if (adviceRequest.value === controller) adviceError.value = '无法连接 AI 建议接口，请参考规则整改建议。'
  } finally {
    if (adviceRequest.value === controller) {
      adviceRequest.value = null
      advising.value = false
    }
  }
}

async function copyCommit() {
  const sha = report.value?.commit_sha
  if (!sha) return
  try {
    await navigator.clipboard.writeText(sha)
    copyStatus.value = '已复制'
  } catch {
    copyStatus.value = '复制失败，请手动选中 SHA'
  }
  clearTimeout(copyTimer)
  copyTimer = setTimeout(() => { copyStatus.value = '' }, 2500)
}

function warningText(code: string) {
  return notices[code] ?? code
}

function fillExample() {
  url.value = example
  invalid.value = ''
}
</script>

<template>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand-lockup">
        <span class="brand-icon"><Connection /></span>
        <strong>RepoCheck</strong>
        <span class="brand-divider" aria-hidden="true" />
        <span class="product-label">仓库接入体检</span>
      </div>
      <a class="api-link" href="/docs" target="_blank" rel="noopener noreferrer"><Files /> 接口文档</a>
    </div>
  </header>

  <main class="workspace">
    <div class="workspace-title">
      <div>
        <h1>Git 仓库接入体检</h1>
        <p>输入公开 GitHub 仓库链接，查看启动准备、跨平台风险和敏感信息线索。</p>
      </div>
      <span class="tag neutral scan-mode"><span aria-hidden="true" /> 按 Commit 静态分析</span>
    </div>

    <section class="card scan-card" aria-label="选择要体检的仓库">
      <form @submit.prevent="scan">
        <label for="repository-url">GitHub 仓库链接</label>
        <div class="submit-row">
          <ElInput id="repository-url" v-model="url" size="large" maxlength="256" :disabled="scanning"
                   placeholder="https://github.com/owner/repository" autocomplete="url" spellcheck="false"
                   :aria-invalid="!!invalid" aria-describedby="repo-help" @input="invalid = ''">
            <template #prefix><Link class="input-icon" /></template>
          </ElInput>
          <ElButton type="primary" size="large" native-type="submit" :loading="scanning" :disabled="scanning" :icon="Search">
            {{ scanning ? '体检中…' : '开始体检' }}
          </ElButton>
        </div>
        <p v-if="invalid" id="repo-help" class="input-error" role="alert">{{ invalid }}</p>
        <div v-else id="repo-help" class="example-row">
          <span>示例仓库</span><button type="button" :disabled="scanning" @click="fillExample">octocat/Hello-World</button>
        </div>
      </form>
      <p v-if="scanning" class="scan-progress" role="status">正在等待扫描结果。仓库获取与文件检查可能需要一些时间。</p>
      <div v-if="scanError" class="feedback scan-failure">
        <ElAlert :title="scanError" type="error" show-icon :closable="false" />
        <ElButton :disabled="scanning" @click="scan">重新体检</ElButton>
      </div>
    </section>

    <section v-if="!report && !scanning && !scanError" class="card empty-panel" aria-labelledby="empty-heading">
      <div class="empty-art" aria-hidden="true">
        <div class="orbit orbit-one" /><div class="orbit orbit-two" />
        <div class="document-art"><DocumentChecked /></div><span class="orbit-point" />
      </div>
      <h2 id="empty-heading">等待仓库体检</h2>
      <p>输入仓库链接后，报告将在这里显示。</p>
      <div class="empty-checks">
        <span><Files /> 项目完整度</span><span><DataAnalysis /> 接入就绪度</span><span><Warning /> 规则风险</span>
      </div>
    </section>

    <template v-if="report?.repository && report.score && report.risk_summary">
      <section class="card report-header" aria-labelledby="report-heading">
        <div class="section-head">
          <div>
            <h2 id="report-heading">{{ name }}</h2>
            <a v-if="link" :href="link" target="_blank" rel="noopener noreferrer">{{ report.repository.url }}</a>
            <span v-else class="muted">{{ report.repository.url }}</span>
          </div>
          <span :class="['tag', report.status === 'partial' ? 'pending' : 'complete']">
            {{ report.status === 'partial' ? '部分完成' : '扫描完成' }}
          </span>
        </div>
        <div class="commit-line"><span>Commit SHA</span><code>{{ report.commit_sha }}</code>
          <button type="button" class="copy-link" @click="copyCommit">{{ copyStatus === '已复制' ? copyStatus : '复制 SHA' }}</button>
          <small v-if="copyStatus && copyStatus !== '已复制'" role="status">{{ copyStatus }}</small>
        </div>
        <div class="report-stats">
          <div><span>文本已扫描</span><strong>{{ report.coverage.text_files_scanned }} <small>个文件</small></strong></div>
          <div><span>已读取</span><strong>{{ formatBytes(report.coverage.bytes_read) }}</strong></div>
          <div><span>已枚举条目</span><strong>{{ report.coverage.entries_seen }}</strong></div>
          <div><span>报告时间</span><strong class="scan-date">{{ formatTime(report.finished_at) }}</strong></div>
        </div>
        <ElAlert v-if="highCredentials" class="feedback credential-alert" type="error" show-icon :closable="false"
                 title="优先整改：发现高风险疑似凭据"
                 description="请先由维护者确认，若有效则撤销或轮换。该事项独立于总体就绪度评分。" />
        <div v-if="report.status === 'partial'" class="feedback">
          <ElAlert title="扫描覆盖有限，评分暂定。未检查的文件仍可能含有风险。" type="warning" show-icon :closable="false" />
        </div>
        <details class="file-group coverage-details" :open="report.status === 'partial'">
          <summary>覆盖范围和跳过原因 <span>{{ skipList.length }} 类</span></summary>
          <p>{{ report.coverage.tree_complete ? 'Git 树枚举完成。' : 'Git 树枚举未完成。' }} 可见普通文件 {{ report.coverage.regular_files_seen }} 个，实际读取 {{ report.coverage.files_read }} 个。扫描规则 v{{ report.scan_rule_version }}。</p>
          <ul v-if="skipList.length || warnings.length" class="skip-list">
            <li v-for="[code, count] in skipList" :key="code">{{ warningText(code) }} <strong>{{ count }}</strong></li>
            <li v-for="warning in warnings" :key="warning.code">{{ warningText(warning.code) }}</li>
          </ul>
          <p v-else>本次扫描没有记录跳过项。</p>
        </details>
      </section>

      <ScorePanel :score="report.score" />
      <EvidencePanel :data="report.completeness" />
      <RiskPanel :summary="report.risk_summary" :findings="report.findings" :partial="report.status === 'partial'" />

      <section class="card advice-card" aria-labelledby="advice-heading">
        <div class="section-head">
          <div><h2 id="advice-heading">接入建议</h2><p>AI 按需使用有限的结构化证据，评分由固定规则计算。</p></div>
          <ElButton :loading="advising" :disabled="advising || !report.report_id" @click="askAdvice">
            {{ advising ? '生成中…' : '生成 AI 建议' }}
          </ElButton>
        </div>
        <ElAlert v-if="adviceError" :title="adviceError" type="info" show-icon :closable="false" class="feedback" />
        <div v-if="advice" class="model-advice">
          <span class="tag brand">模型生成 · 需人工复核</span>
          <p>{{ advice.summary }}</p>
          <ol>
            <li v-for="(action, index) in advice.actions" :key="index">
              <strong>优先级 {{ action.priority }} · {{ action.title }}</strong><p>{{ action.detail }}</p>
            </li>
          </ol>
          <template v-if="advice.preparation.length"><h3>接入准备</h3><ul><li v-for="(item, index) in advice.preparation" :key="index">{{ item }}</li></ul></template>
          <template v-if="advice.manual_checks.length"><h3>人工确认</h3><ul><li v-for="(item, index) in advice.manual_checks" :key="index">{{ item }}</li></ul></template>
        </div>
        <h3>规则整改建议</h3>
        <ul v-if="report.risk_summary.recommendations.length" class="recommendations">
          <li v-for="item in report.risk_summary.recommendations" :key="item.rule_id"><code>{{ item.rule_id }}</code><span>{{ item.message }}</span></li>
        </ul>
        <p v-else class="muted">{{ report.status === 'partial' ? '可见范围内暂无规则整改建议，优先复核跳过项。' : '本次扫描没有触发规则整改建议。' }}</p>
      </section>
    </template>
    <footer>RepoCheck <span>·</span> 结果基于所示 Git Commit 的静态证据</footer>
  </main>
</template>
