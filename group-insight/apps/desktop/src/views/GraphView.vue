<script setup lang="ts">
import { ref, watch } from "vue";
import { api } from "../api/client";
import { useAppStore } from "../stores/app";
import ChartPanel from "../components/ChartPanel.vue";

const store = useAppStore();
const mode = ref("merged");
const graph = ref<any>(null);

async function load() {
  if (!store.groupId) return;
  const params = new URLSearchParams(store.rangeParams());
  graph.value = await api(`/api/v1/stats/groups/${store.groupId}/interactions?${params}`);
}
watch(() => [store.groupId, store.start, store.endInclusive], load, { immediate: true });

const option = () => {
  const view = mode.value === "merged" ? graph.value?.merged : graph.value?.by_type?.[mode.value];
  return {
    tooltip: {},
    series: [{
      type: "graph",
      layout: "force",
      roam: true,
      label: { show: true },
      force: { repulsion: 180 },
      data: (view?.nodes || []).map((node: any) => ({ id: node.id, name: node.name, value: node.messages, symbolSize: 16 + Math.sqrt(node.messages || 1) * 6 })),
      links: (view?.links || []).map((link: any) => ({ source: link.source, target: link.target, value: link.value, lineStyle: { width: Math.max(1, Math.min(8, link.value)) } })),
    }],
  };
};
</script>

<template>
  <section class="panel">
    <h2>互动图谱</h2>
    <p>{{ graph?.disclaimer }}</p>
    <el-radio-group v-model="mode">
      <el-radio-button value="merged">合并</el-radio-button>
      <el-radio-button value="reply">回复</el-radio-button>
      <el-radio-button value="mention">提及</el-radio-button>
    </el-radio-group>
    <p v-if="graph && !graph.merged.edge_count">这个范围没有可验证的回复或提及。</p>
    <ChartPanel v-else-if="graph" :option="option()" />
  </section>
</template>
