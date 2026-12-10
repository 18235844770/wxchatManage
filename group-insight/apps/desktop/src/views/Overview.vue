<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useAppStore } from "../stores/app";
import { api } from "../api/client";
import ChartPanel from "../components/ChartPanel.vue";

const store = useAppStore();
const loading = ref(true);
const error = ref("");
const data = ref<any>(null);

async function load() {
  if (!store.start || !store.endInclusive) {
    loading.value = false;
    return;
  }
  loading.value = true;
  error.value = "";
  try {
    const params = new URLSearchParams(store.rangeParams());
    data.value = await api(`/api/v1/stats/overview?${params}`);
  } catch (err) {
    error.value = err instanceof Error ? err.message : "加载失败";
  } finally {
    loading.value = false;
  }
}

async function sample() {
  await api("/api/v1/imports/sample", { method: "POST" });
  await store.bootstrap();
  await load();
}

onMounted(load);
watch(() => [store.start, store.endInclusive], load);

const option = () => ({
  tooltip: { trigger: "axis" },
  grid: { left: 40, right: 16, top: 24, bottom: 28 },
  xAxis: { type: "category", data: data.value?.trend?.map((item: any) => item.date.slice(5)) || [] },
  yAxis: { type: "value" },
  series: [{ type: "line", smooth: true, data: data.value?.trend?.map((item: any) => item.messages) || [], areaStyle: { color: "rgba(14,124,102,0.15)" }, color: "#0e7c66" }],
});
</script>

<template>
  <div v-if="loading" class="state">正在汇总已导入的消息…</div>
  <div v-else-if="error" class="state">{{ error }} <el-button @click="load">重试</el-button></div>
  <div v-else-if="!store.groups.length" class="panel state">
    <p>还没有已授权的群。可以导入 JSONL / CSV，或先载入合成样本。</p>
    <el-button type="primary" @click="sample">导入合成样本</el-button>
  </div>
  <template v-else>
    <div class="cards">
      <div class="card"><div class="label">消息总量</div><strong>{{ data.totals.messages }}</strong></div>
      <div class="card"><div class="label">活跃群</div><strong>{{ data.totals.active_groups }}</strong></div>
      <div class="card"><div class="label">活跃成员</div><strong>{{ data.totals.active_members }}</strong></div>
      <div class="card"><div class="label">日均消息</div><strong>{{ Number(data.totals.daily_average).toFixed(1) }}</strong></div>
    </div>
    <section class="panel">
      <h2>每日消息</h2>
      <p v-if="data.pop.reason">{{ data.pop.label }}</p>
      <p v-else>环比 {{ (data.pop.value * 100).toFixed(1) }}%</p>
      <ChartPanel :option="option()" />
    </section>
    <section class="panel">
      <h2>群排行</h2>
      <el-table :data="data.group_rank">
        <el-table-column prop="name" label="群" />
        <el-table-column prop="messages" label="消息" width="100" />
        <el-table-column prop="active_members" label="活跃成员" width="120" />
        <el-table-column label="活跃率" width="160">
          <template #default="{ row }">{{ row.activity_rate.value == null ? "未知" : (row.activity_rate.value * 100).toFixed(1) + "%" }}</template>
        </el-table-column>
      </el-table>
    </section>
  </template>
</template>
