<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api, ApiError } from "../api/client";
import { useAppStore } from "../stores/app";
import ChartPanel from "../components/ChartPanel.vue";

const route = useRoute();
const store = useAppStore();
const loading = ref(true);
const error = ref("");
const denied = ref(false);
const stats = ref<any>(null);
const heat = ref<any>(null);
const members = ref<any[]>([]);
const groupId = computed(() => String(route.params.id || store.groupId));

async function load() {
  if (!groupId.value) {
    loading.value = false;
    stats.value = null;
    return;
  }
  loading.value = true;
  error.value = "";
  denied.value = false;
  try {
    const params = new URLSearchParams(store.rangeParams());
    stats.value = await api(`/api/v1/stats/groups/${groupId.value}?${params}`);
    heat.value = await api(`/api/v1/stats/groups/${groupId.value}/heatmap?${params}`);
    members.value = (await api<{ members: any[] }>(`/api/v1/stats/groups/${groupId.value}/members?${params}`)).members.slice(0, 8);
  } catch (err) {
    denied.value = err instanceof ApiError && err.status === 403;
    error.value = err instanceof Error ? err.message : "加载失败";
  } finally {
    loading.value = false;
  }
}

onMounted(load);
watch(groupId, load);
watch(() => [store.start, store.endInclusive], load);

const trend = () => ({
  tooltip: { trigger: "axis" },
  xAxis: { type: "category", data: stats.value?.trend?.map((item: any) => item.date.slice(5)) || [] },
  yAxis: { type: "value" },
  series: [{ type: "bar", data: stats.value?.trend?.map((item: any) => item.messages) || [], color: "#0e7c66" }],
});
const heatmap = () => ({
  tooltip: {},
  grid: { left: 56, right: 16, top: 16, bottom: 24 },
  xAxis: { type: "category", data: heat.value?.hours || [] },
  yAxis: { type: "category", data: heat.value?.weekday_labels || [] },
  visualMap: { min: 0, max: 10, show: false, inRange: { color: ["#f4efe6", "#0e7c66"] } },
  series: [{ type: "heatmap", data: (heat.value?.matrix || []).flatMap((row: number[], weekday: number) => row.map((value, hour) => [hour, weekday, value])) }],
});
</script>

<template>
  <div v-if="!groupId" class="state">请先在顶部选择一个已授权的群。</div>
  <div v-else-if="loading" class="state">正在计算群统计…</div>
  <div v-else-if="denied" class="state">该群授权已撤销，不能继续查看。</div>
  <div v-else-if="error" class="state">{{ error }}</div>
  <template v-else>
    <div v-if="!stats.coverage.range_within_imported_span" class="banner">{{ stats.coverage.note }}</div>
    <div class="cards">
      <div class="card"><div class="label">消息</div><strong>{{ stats.totals.messages }}</strong></div>
      <div class="card"><div class="label">活跃成员</div><strong>{{ stats.totals.active_members }}</strong></div>
      <div class="card"><div class="label">活跃率</div><strong>{{ stats.activity_rate.value == null ? "未知" : (stats.activity_rate.value * 100).toFixed(1) + "%" }}</strong></div>
      <div class="card"><div class="label">日均</div><strong>{{ Number(stats.totals.daily_average).toFixed(1) }}</strong></div>
    </div>
    <p>{{ stats.activity_rate.label }}</p>
    <section class="panel"><h2>消息趋势</h2><ChartPanel :option="trend()" /></section>
    <section class="panel"><h2>星期 × 小时</h2><ChartPanel :option="heatmap()" /></section>
    <section class="panel">
      <h2>类型分布</h2>
      <el-table :data="stats.type_distribution">
        <el-table-column prop="type" label="类型" />
        <el-table-column prop="count" label="条数" />
      </el-table>
    </section>
    <section class="panel">
      <h2>成员排行</h2>
      <el-table :data="members">
        <el-table-column prop="rank" label="名次" width="80" />
        <el-table-column prop="display_name" label="成员" />
        <el-table-column prop="messages" label="消息" width="100" />
      </el-table>
    </section>
    <section class="panel">
      <h2>类型与冷场</h2>
      <p>{{ stats.silence.note }} 最长间隔 {{ stats.silence.max_ms == null ? "无" : Math.round(stats.silence.max_ms / 60000) + " 分钟" }}。</p>
      <p>{{ stats.segment_note }} 当前切出 {{ stats.segments.length }} 段。</p>
    </section>
  </template>
</template>
