<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElButton } from 'element-plus'
import type { Category, Finding, RiskSummary, Severity } from './types'
import { categoryLabels, severityLabels } from './presentation'

const props = defineProps<{ summary: RiskSummary; findings: Finding[]; partial: boolean }>()
const severity = ref<Severity | ''>('')
const category = ref<Category | ''>('')
const page = ref(1)
const pageSize = 8
const severities = Object.keys(severityLabels) as Severity[]
const confidenceLabels = { high: '高', medium: '中', low: '低' }
const dispositionLabels = { actionable: '明确的接入风险', review: '需人工核验', context_only: '上下文线索' }
const contextLabels = {
  documentation: '文档或示例', usage: '帮助文本', test_fixture: '测试数据', synthetic_test: '合成凭据',
  rule_definition: '规则或替换标记', container: '容器内部路径', platform_fallback: '平台后备路径', runtime: '实际文件访问',
}
const categories = Object.keys(categoryLabels) as Category[]
const order = (value: Finding) => severities.indexOf(value.severity) * 3 + categories.indexOf(value.category)
const compare = (a: string, b: string) => a < b ? -1 : a > b ? 1 : 0
const filtered = computed(() => props.findings.filter(item =>
  (!severity.value || item.severity === severity.value) && (!category.value || item.category === category.value),
).sort((a, b) => order(a) - order(b) || compare(a.rule_id, b.rule_id) || compare(a.path, b.path)
  || (a.line ?? 0) - (b.line ?? 0)))
const recommendations = computed(() => Object.fromEntries(props.summary.recommendations
  .map(action => [action.rule_id, action.message])))
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
watch([severity, category], () => { page.value = 1 })
</script>

<template>
  <section class="card risk-card" aria-labelledby="risk-heading">
    <div class="section-head">
      <div><h2 id="risk-heading">风险清单</h2><p>规则命中需结合上下文核实。列表优先展示严重程度较高的命中。</p></div>
      <span v-if="summary.truncated" class="tag pending">命中已截断</span>
    </div>
    <div class="risk-overview">
      <div v-for="level in severities" :key="level" :class="['risk-stat', level]">
        <span>{{ severityLabels[level] }}</span><strong>{{ summary.by_severity[level] }}</strong>
      </div>
    </div>
    <div class="risk-groups">
      <span v-for="kind in categories" :key="kind">{{ categoryLabels[kind] }} {{ summary.by_category[kind] }}</span>
      <span>{{ summary.affected_files_lower_bound ? '至少 ' : '' }}{{ summary.affected_files }} 个受影响文件</span>
    </div>
    <template v-if="findings.length">
      <details class="hit-counts">
        <summary>各规则命中数</summary>
        <div class="tags"><span v-for="(count, rule) in summary.by_rule" :key="rule" class="tag neutral">{{ rule }} · {{ count }}</span></div>
      </details>
      <div class="filters">
        <label>风险等级
          <select v-model="severity" aria-label="风险等级">
            <option value="">全部等级</option><option v-for="level in severities" :key="level" :value="level">{{ severityLabels[level] }}</option>
          </select>
        </label>
        <label>风险类别
          <select v-model="category" aria-label="风险类别">
            <option value="">全部类别</option><option v-for="kind in categories" :key="kind" :value="kind">{{ categoryLabels[kind] }}</option>
          </select>
        </label>
        <span class="muted hit-label" aria-live="polite">{{ filtered.length }} 条匹配</span>
      </div>
      <p v-if="!visible.length" class="inline-empty">当前筛选条件下没有命中。</p>
      <details v-for="(item, index) in visible" :key="[page, severity, category, index].join('-')" class="finding">
        <summary>
          <span :class="['tag', item.severity]">{{ severityLabels[item.severity] }}</span>
          <span>{{ categoryLabels[item.category] }}</span>
          <code>{{ item.rule_id }}</code>
          <code class="finding-path">{{ item.path }}<template v-if="item.line !== null">:{{ item.line }}</template></code>
        </summary>
        <dl>
          <dt>证据性质</dt><dd>{{ item.certainty === 'observed' ? '检测事实' : '疑似待确认' }}</dd>
          <template v-if="item.confidence"><dt>规则置信度</dt><dd>{{ confidenceLabels[item.confidence] }}</dd></template>
          <template v-if="item.disposition"><dt>处置判断</dt><dd>{{ dispositionLabels[item.disposition] }}</dd></template>
          <template v-if="item.context"><dt>来源语境</dt><dd>{{ contextLabels[item.context] }}</dd></template>
          <dt>脱敏证据</dt><dd><code>{{ item.evidence }}</code></dd>
          <dt>处置建议</dt><dd>{{ item.disposition === 'context_only' ? '保留检测证据，可核对该上下文。' : recommendations[item.rule_id] }}</dd>
        </dl>
      </details>
      <div v-if="pageCount > 1" class="pagination" aria-label="风险分页">
        <ElButton size="small" :disabled="page === 1" @click="page--">上一页</ElButton>
        <span>第 {{ page }} / {{ pageCount }} 页</span>
        <ElButton size="small" :disabled="page === pageCount" @click="page++">下一页</ElButton>
      </div>
    </template>
    <p v-else class="inline-empty">{{ partial ? '已扫描范围内没有规则命中，其他文件的风险仍未知。' : '已扫描范围内没有规则命中。' }}</p>
  </section>
</template>
