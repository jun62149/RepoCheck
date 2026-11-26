<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init, use } from 'echarts/core'
import type { EChartsType } from 'echarts/core'
import { PieChart } from 'echarts/charts'
import { CanvasRenderer } from 'echarts/renderers'
import type { Score } from './types'
import { gradeLabels } from './presentation'

use([PieChart, CanvasRenderer])
const props = defineProps<{ score: Score }>()
const target = ref<HTMLDivElement | null>(null)
const dimensionLabels: Record<string, string> = {
  documentation: '项目文档完整度', dependencies: '依赖管理完整度', startup: '启动入口完整度',
  portability: '跨平台兼容性', security: '敏感信息安全性',
}
let chart: EChartsType | undefined
let observer: ResizeObserver | undefined
function paint() {
  chart?.setOption({
    animation: false,
    series: [{
      type: 'pie', radius: ['82%', '94%'], center: ['50%', '50%'], silent: true, label: { show: false },
      data: [
        { value: props.score.total, itemStyle: { color: props.score.confidence === 'provisional' ? '#bf7a15' : '#6054d7' } },
        { value: props.score.maximum - props.score.total, itemStyle: { color: '#ececf5' } },
      ],
    }],
  })
}
onMounted(() => {
  if (!target.value) return
  chart = init(target.value)
  paint()
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(target.value)
})
watch(() => props.score, paint)
onBeforeUnmount(() => { observer?.disconnect(); chart?.dispose() })
</script>

<template>
  <section class="card score-card" aria-labelledby="score-heading">
    <div class="section-head">
      <div><h2 id="score-heading">接入就绪度</h2><p>静态接入条件评估，实际运行能力需单独验证。</p></div>
      <span class="tag neutral">规则 v{{ score.score_version }}</span>
    </div>
    <div class="score-grid">
      <div class="score-overall">
        <div class="score-dial">
          <div ref="target" class="score-chart" aria-hidden="true" />
          <div class="score-number"><strong>{{ score.total }}</strong><span>/ {{ score.maximum }} 分</span></div>
        </div>
        <span :class="['tag', score.confidence === 'provisional' ? 'pending' : 'brand']">{{ gradeLabels[score.grade] }}</span>
        <p>{{ score.confidence === 'provisional' ? '基于已取得的证据，覆盖不足会影响评分。' : '展开任一维度，查看得分依据。' }}</p>
      </div>
      <div class="score-dimensions">
        <details v-for="dimension in score.dimensions" :key="dimension.id" class="dimension">
          <summary>
            <span>{{ dimensionLabels[dimension.id] ?? dimension.id }}</span>
            <strong>{{ dimension.score }}<small> / {{ dimension.maximum }}</small></strong>
            <span class="meter" role="meter" :aria-label="dimensionLabels[dimension.id]" :aria-valuenow="dimension.score" :aria-valuemax="dimension.maximum" aria-valuemin="0">
              <span :style="{ width: (100 * dimension.score / dimension.maximum) + '%' }" />
            </span>
          </summary>
          <ul class="dimension-reasons">
            <li v-for="reason in dimension.reasons" :key="reason.code">
              <b>{{ reason.points > 0 ? '+' + reason.points : reason.points }}</b>{{ reason.message }}
            </li>
          </ul>
        </details>
      </div>
    </div>
  </section>
</template>
