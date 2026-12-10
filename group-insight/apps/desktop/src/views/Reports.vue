<script setup lang="ts">
import { ref } from "vue";
import { api, download } from "../api/client";
import { useAppStore } from "../stores/app";
import { reportPeriod } from "../utils/format";

const store = useAppStore();
const kind = ref("daily");
const reports = ref<any[]>([]);
const html = ref("");
const error = ref("");

async function generate() {
  error.value = "";
  const period = reportPeriod(kind.value, store.start);
  try {
    const report = await api<any>("/api/v1/reports", { method: "POST", body: JSON.stringify({ group_id: store.groupId, kind: kind.value, period_start: period.start, period_end: period.end }) });
    html.value = report.html;
    reports.value = (await api<{ items: any[] }>(`/api/v1/reports?group_id=${store.groupId}`)).items;
  } catch (err) {
    error.value = err instanceof Error ? err.message : "生成失败";
  }
}
async function exportSummary() {
  const range = store.rangeParams();
  await download("/api/v1/exports", { group_id: store.groupId, kind: "summary", format: "xlsx", ...range }, "summary.xlsx");
}
</script>

<template>
  <section class="panel">
    <h2>报告</h2>
    <p>报告用固定模板填入计数和关键词，不写语义总结。日报取所选开始日，周报取连续 7 天，月报和年报取该日期所在的自然月或自然年。</p>
    <div style="display: flex; gap: 8px">
      <el-select v-model="kind" style="width: 160px">
        <el-option label="日报（1 天）" value="daily" />
        <el-option label="周报（7 天）" value="weekly" />
        <el-option label="月报" value="monthly" />
        <el-option label="年报" value="yearly" />
      </el-select>
      <el-button type="primary" @click="generate">生成</el-button>
      <el-button @click="exportSummary">导出汇总 Excel</el-button>
    </div>
    <p v-if="error">{{ error }}</p>
    <iframe v-if="html" sandbox="" :srcdoc="html" style="width: 100%; min-height: 420px; border: 1px solid #e4ddd0; margin-top: 12px"></iframe>
  </section>
</template>
