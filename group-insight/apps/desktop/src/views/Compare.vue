<script setup lang="ts">
import { ref } from "vue";
import { api } from "../api/client";
import { useAppStore } from "../stores/app";

const store = useAppStore();
const selected = ref<string[]>([]);
const result = ref<any>(null);
const error = ref("");

async function load() {
  if (selected.value.length < 2) return;
  error.value = "";
  const params = new URLSearchParams({ group_ids: selected.value.join(","), ...store.rangeParams() });
  try {
    result.value = await api(`/api/v1/stats/compare?${params}`);
  } catch (err) {
    error.value = err instanceof Error ? err.message : "对比失败";
  }
}
</script>

<template>
  <section class="panel">
    <h2>多群对比</h2>
    <p>共同成员只按同一数据源里的稳定标识取交集，不按昵称合并。</p>
    <el-select v-model="selected" multiple placeholder="选择至少两个群" style="width: 100%; margin-bottom: 12px">
      <el-option v-for="group in store.groups" :key="group.id" :label="group.name" :value="group.id" />
    </el-select>
    <el-button type="primary" :disabled="selected.length < 2" @click="load">对比</el-button>
    <p v-if="error">{{ error }}</p>
    <template v-if="result">
      <el-table :data="result.groups" style="margin-top: 12px">
        <el-table-column prop="name" label="群" />
        <el-table-column prop="messages" label="消息" />
        <el-table-column prop="active_members" label="活跃成员" />
        <el-table-column label="活跃率">
          <template #default="{ row }">{{ row.activity_rate.value == null ? "未知" : (row.activity_rate.value * 100).toFixed(1) + "%" }}</template>
        </el-table-column>
      </el-table>
      <h3>共同成员</h3>
      <p v-if="!result.common_members_reliable">有群缺少完整成员快照，下面的交集只反映已见到的标识。</p>
      <el-empty v-if="!result.common_members.length" description="授权范围内没有共同的稳定标识" />
      <ul v-else><li v-for="member in result.common_members" :key="member.external_id">{{ member.display_name }}（{{ member.external_id }}）</li></ul>
      <h3>共同词</h3>
      <el-empty v-if="!result.common_tokens.length" description="没有重合的表层词" />
      <ul v-else><li v-for="token in result.common_tokens" :key="token.token">{{ token.token }}</li></ul>
    </template>
  </section>
</template>
