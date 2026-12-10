<script setup lang="ts">
import { ref, watch } from "vue";
import { api } from "../api/client";
import { useAppStore } from "../stores/app";
import ChartPanel from "../components/ChartPanel.vue";

const store = useAppStore();
const tokens = ref<any[]>([]);
const note = ref("");

async function load() {
  if (!store.groupId) return;
  const params = new URLSearchParams(store.rangeParams());
  const payload = await api<any>(`/api/v1/stats/groups/${store.groupId}/words?${params}`);
  tokens.value = payload.tokens;
  note.value = payload.note;
}
watch(() => [store.groupId, store.start, store.endInclusive], load, { immediate: true });
const option = () => ({
  grid: { left: 80, right: 16, top: 16, bottom: 24 },
  xAxis: { type: "value" },
  yAxis: { type: "category", data: tokens.value.slice(0, 15).map((item) => item.token).reverse() },
  series: [{ type: "bar", data: tokens.value.slice(0, 15).map((item) => item.count).reverse(), color: "#c47b2b" }],
});
</script>

<template>
  <section class="panel">
    <h2>词频</h2>
    <p>{{ note }}</p>
    <el-empty v-if="!tokens.length" description="这个范围没有留下可用的词" />
    <template v-else>
      <ChartPanel :option="option()" />
      <el-table :data="tokens">
        <el-table-column prop="token" label="词" />
        <el-table-column prop="count" label="次数" width="120" />
      </el-table>
    </template>
  </section>
</template>
