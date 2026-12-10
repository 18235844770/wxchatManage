<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api } from "../api/client";
import { useAppStore } from "../stores/app";

const store = useAppStore();
const rules = ref<any[]>([]);
const notices = ref<any[]>([]);
const form = ref({ rule_type: "contains", pattern: "", cooldown_seconds: 300 });
const sample = ref("");
const matched = ref<boolean | null>(null);

async function load() {
  if (!store.groupId) return;
  rules.value = (await api<{ items: any[] }>(`/api/v1/subscriptions?group_id=${store.groupId}`)).items;
  notices.value = (await api<{ items: any[] }>("/api/v1/notifications")).items;
}
async function create() {
  await api("/api/v1/subscriptions", { method: "POST", body: JSON.stringify({ ...form.value, group_id: store.groupId }) });
  form.value.pattern = "";
  await load();
}
async function test(id: string) {
  matched.value = (await api<{ matched: boolean }>(`/api/v1/subscriptions/${id}/test`, { method: "POST", body: JSON.stringify({ text: sample.value }) })).matched;
}
async function toggle(row: { id: string; enabled: boolean }) {
  await api(`/api/v1/subscriptions/${row.id}`, { method: "PATCH", body: JSON.stringify({ enabled: !row.enabled }) });
  await load();
}
async function remove(id: string) {
  await api(`/api/v1/subscriptions/${id}`, { method: "DELETE" });
  await load();
}
onMounted(load);
</script>

<template>
  <section class="panel">
    <h2>关键词订阅</h2>
    <p>匹配在本机完成。历史导入默认不刷提醒。正则有长度和嵌套量词限制。</p>
    <div style="display: flex; gap: 8px">
      <el-select v-model="form.rule_type" style="width: 140px">
        <el-option label="包含" value="contains" />
        <el-option label="精确" value="exact" />
        <el-option label="正则" value="regex" />
      </el-select>
      <el-input v-model="form.pattern" placeholder="规则" />
      <el-button type="primary" @click="create">添加</el-button>
    </div>
    <el-table :data="rules" style="margin-top: 12px">
      <el-table-column prop="rule_type" label="类型" width="100" />
      <el-table-column prop="pattern" label="规则" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-button link @click="toggle(row)">{{ row.enabled ? "启用" : "停用" }}</el-button>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="180">
        <template #default="{ row }">
          <el-button link @click="test(row.id)">测试</el-button>
          <el-button link type="danger" @click="remove(row.id)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-input v-model="sample" placeholder="用一段文字测试选中的规则" style="margin-top: 12px" />
    <p v-if="matched !== null">测试结果：{{ matched ? "命中" : "未命中" }}。测试不会创建提醒。</p>
    <h3>提醒</h3>
    <el-empty v-if="!notices.length" description="还没有提醒" />
    <ul v-else><li v-for="item in notices" :key="item.id">消息 {{ item.message_id }} · {{ item.read_at ? "已读" : "未读" }}</li></ul>
  </section>
</template>
