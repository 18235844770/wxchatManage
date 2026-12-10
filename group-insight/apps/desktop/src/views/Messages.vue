<script setup lang="ts">
import { ref, watch } from "vue";
import { api } from "../api/client";
import { useAppStore } from "../stores/app";
import { highlight } from "../utils/format";

const store = useAppStore();
const query = ref("");
const type = ref("");
const items = ref<any[]>([]);
const nextCursor = ref<string | null>(null);
const error = ref("");
const loading = ref(false);

async function load(append = false) {
  if (!store.groupId) return;
  loading.value = true;
  error.value = "";
  try {
    const params = new URLSearchParams({ group_id: store.groupId, limit: "50", ...store.rangeParams() });
    if (query.value) params.set("q", query.value);
    if (type.value) params.set("type", type.value);
    if (append && nextCursor.value) params.set("cursor", nextCursor.value);
    const path = query.value ? `/api/v1/search?${params}` : `/api/v1/groups/${store.groupId}/messages?${params}`;
    const payload = await api<{ items: any[]; next_cursor: string | null }>(path);
    items.value = append ? items.value.concat(payload.items) : payload.items;
    nextCursor.value = payload.next_cursor;
  } catch (err) {
    error.value = err instanceof Error ? err.message : "检索失败";
  } finally {
    loading.value = false;
  }
}

watch(() => [store.groupId, store.start, store.endInclusive], () => load(false), { immediate: true });
</script>

<template>
  <section class="panel">
    <h2>消息检索</h2>
    <div style="display: flex; gap: 8px; margin-bottom: 12px">
      <el-input v-model="query" placeholder="关键词、短语或表情" @keyup.enter="load" />
      <el-select v-model="type" clearable placeholder="类型" style="width: 140px">
        <el-option v-for="item in ['text','image','voice','video','sticker','file','link','system','unknown']" :key="item" :label="item" :value="item" />
      </el-select>
      <el-button type="primary" @click="load(false)">检索</el-button>
    </div>
    <div v-if="!store.groupId" class="state">请选择群。</div>
    <div v-else-if="loading" class="state">正在检索…</div>
    <div v-else-if="error" class="state">{{ error }}</div>
    <el-empty v-else-if="!items.length" description="这个范围里没有匹配的消息" />
    <article v-for="item in items" :key="item.id" style="padding: 10px 0; border-bottom: 1px solid #e4ddd0">
      <div style="color: #6d6256; font-size: 12px">{{ item.sender_name || "系统" }} · {{ item.local_date }} {{ String(item.local_hour).padStart(2, "0") }}:00 · {{ item.type }}</div>
      <p><template v-for="(part, index) in highlight(item.text || '', query)" :key="index"><mark v-if="part.hit" class="hit">{{ part.text }}</mark><span v-else>{{ part.text }}</span></template></p>
    </article>
    <el-button v-if="nextCursor" @click="load(true)">加载更早的消息</el-button>
  </section>
</template>
