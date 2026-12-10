<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useAppStore } from "../stores/app";

const store = useAppStore();
const ready = ref(false);
const links = [
  ["/", "数据总览"],
  ["/groups", "群聊管理"],
  ["/messages", "消息检索"],
  ["/members", "成员分析"],
  ["/words", "词频分析"],
  ["/graph", "互动图谱"],
  ["/compare", "多群对比"],
  ["/reports", "报告中心"],
  ["/settings", "系统设置"],
];

onMounted(async () => {
  await store.bootstrap();
  ready.value = true;
});
</script>

<template>
  <div class="shell">
    <aside class="side">
      <div class="brand">GroupInsight<small>本地群聊统计</small></div>
      <nav>
        <router-link v-for="[path, label] in links" :key="path" :to="path">{{ label }}</router-link>
      </nav>
    </aside>
    <section class="main">
      <header class="top">
        <el-date-picker
          :model-value="store.start && store.endInclusive ? [store.start, store.endInclusive] : undefined"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="至"
          start-placeholder="开始"
          end-placeholder="结束"
          @update:model-value="(value: string[] | null) => { if (value) { store.start = value[0]; store.endInclusive = value[1]; } }"
        />
        <el-select v-model="store.groupId" placeholder="选择群" style="width: 220px" clearable>
          <el-option v-for="group in store.groups" :key="group.id" :label="group.name" :value="group.id" />
        </el-select>
        <span style="margin-left: auto; color: #66717c">{{ store.timezone }}</span>
      </header>
      <div v-if="store.offline" class="banner" style="margin: 12px 20px 0">本地服务未连接。请先启动后端，页面数据暂时不可用。</div>
      <div v-if="!ready" class="content state">正在连接本地服务…</div>
      <div v-else class="content">
        <router-view />
      </div>
      <footer class="foot">{{ store.syncLabel }} · 统计只描述已导入消息，不推断性格、关系或心理状态 · {{ store.algorithm }} · {{ store.version }}</footer>
    </section>
  </div>
</template>
