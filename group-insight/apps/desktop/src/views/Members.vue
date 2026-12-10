<script setup lang="ts">
import { ref, watch } from "vue";
import { api } from "../api/client";
import { useAppStore } from "../stores/app";

const store = useAppStore();
const rows = ref<any[]>([]);
const note = ref("");
const error = ref("");

async function load() {
  if (!store.groupId) return;
  error.value = "";
  try {
    const params = new URLSearchParams(store.rangeParams());
    const payload = await api<any>(`/api/v1/stats/groups/${store.groupId}/members?${params}`);
    rows.value = payload.members;
    note.value = payload.note;
  } catch (err) {
    error.value = err instanceof Error ? err.message : "加载失败";
  }
}

watch(() => [store.groupId, store.start, store.endInclusive], load, { immediate: true });
</script>

<template>
  <section class="panel">
    <h2>成员分析</h2>
    <p>{{ note }}</p>
    <div v-if="error" class="state">{{ error }}</div>
    <el-empty v-else-if="!rows.length" description="当前群没有成员记录" />
    <el-table v-else :data="rows">
      <el-table-column prop="rank" label="名次" width="80" />
      <el-table-column prop="display_name" label="成员" />
      <el-table-column prop="messages" label="消息" width="90" />
      <el-table-column label="占比" width="100">
        <template #default="{ row }">{{ row.share == null ? "未知" : (row.share * 100).toFixed(1) + "%" }}</template>
      </el-table-column>
      <el-table-column prop="active_days" label="活跃天数" width="110" />
      <el-table-column label="平均文本长度" width="140">
        <template #default="{ row }">{{ row.avg_text_length == null ? "—" : Number(row.avg_text_length).toFixed(1) }}</template>
      </el-table-column>
      <el-table-column prop="replies" label="回复" width="80" />
      <el-table-column prop="mentions" label="提及" width="80" />
    </el-table>
  </section>
</template>
