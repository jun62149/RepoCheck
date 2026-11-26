<script setup lang="ts">
import { computed } from 'vue'
import type { Completeness } from './types'
import { ecosystems, topicLabels } from './presentation'

const props = defineProps<{ data: Completeness }>()
const fileSections = computed(() => [
  { title: '依赖清单', files: props.data.dependency_manifests, empty: '可见文件中未识别到依赖清单。' },
  { title: '候选启动入口', files: props.data.startup_entries, empty: '可见文件中未识别到候选启动入口。' },
  { title: '跨平台相关文件', files: props.data.cross_platform_files, empty: '可见文件中未识别到跨平台相关文件。' },
])
const stack = computed(() => [...new Set([...props.data.dependency_manifests, ...props.data.startup_entries]
  .map(file => file.kind === 'node_package_script' ? 'node' : file.kind)
  .filter(kind => ['python', 'node', 'java', 'dotnet', 'go', 'rust', 'ruby', 'php'].includes(kind)))].sort())
</script>

<template>
  <section class="card" aria-labelledby="files-heading">
    <div class="section-head">
      <div><h2 id="files-heading">项目完整度</h2><p>展开分类查看检测到的文件和说明线索。</p></div>
      <div v-if="stack.length" class="tags"><span v-for="kind in stack" :key="kind" class="tag neutral">{{ ecosystems[kind] }}</span></div>
      <span v-else class="tag neutral">暂无生态线索</span>
    </div>
    <details class="file-group">
      <summary>README 和说明线索 <span>{{ data.readmes.length }} 项</span></summary>
      <p v-if="!data.readmes.length" class="muted">可见文件中未发现 README。</p>
      <ul v-else class="evidence-list">
        <li v-for="(item, index) in data.readmes" :key="index">
          <code>{{ item.path }}</code>
          <span v-if="item.sections === null" class="muted">文本未检查</span>
          <span v-else-if="!item.sections.length" class="muted">已检查，未识别到说明线索</span>
          <div v-else class="tags">
            <span v-for="topic in item.sections" :key="topic" class="tag brand">{{ topicLabels[topic] }}
              <template v-if="item.section_evidence?.[topic]?.length">· {{ item.section_evidence[topic]?.map(kind => kind === 'heading' ? '标题' : '命令').join('、') }}</template>
            </span>
          </div>
        </li>
      </ul>
    </details>
    <details v-for="section in fileSections" :key="section.title" class="file-group">
      <summary>{{ section.title }} <span>{{ section.files.length }} 项</span></summary>
      <p v-if="!section.files.length" class="muted">{{ section.empty }}</p>
      <ul v-else class="evidence-list">
        <li v-for="(file, index) in section.files" :key="index">
          <code>{{ file.path }}</code><span class="tag neutral">{{ ecosystems[file.kind] ?? file.kind }}</span>
        </li>
      </ul>
    </details>
  </section>
</template>
