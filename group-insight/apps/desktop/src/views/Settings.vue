<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, setToken } from "../api/client";
import { useAppStore } from "../stores/app";

const store = useAppStore();
const form = ref<any>({});
const backups = ref<any[]>([]);
const token = ref("");
const message = ref("");

async function load() {
  form.value = await api("/api/v1/system");
  backups.value = (await api<{ items: any[] }>("/api/v1/system/backups")).items;
}
async function save() {
  await api("/api/v1/system", { method: "PATCH", body: JSON.stringify({
    timezone: form.value.timezone,
    extra_stopwords: form.value.extra_stopwords,
    user_dict: form.value.user_dict,
    filter_noise: form.value.filter_noise,
    min_token_len: Number(form.value.min_token_len),
    segment_gap_minutes: Number(form.value.segment_gap_minutes),
    silence_gap_minutes: Number(form.value.silence_gap_minutes),
    quiet_start: form.value.quiet_start,
    quiet_end: form.value.quiet_end,
    retention_days: form.value.retention_days ? Number(form.value.retention_days) : undefined,
    clear_retention: !form.value.retention_days,
  }) });
  message.value = "已保存。修改时区或词典后，相关日期会重算。";
  await store.bootstrap();
}
async function backup() {
  const result = await api<{ filename: string }>("/api/v1/system/backup", { method: "POST" });
  message.value = `已创建备份 ${result.filename}`;
  await load();
}
async function restore(filename: string) {
  await api("/api/v1/system/restore", { method: "POST", body: JSON.stringify({ filename, confirm: true }) });
  message.value = "已从备份恢复。";
  await store.bootstrap();
  await load();
}
function saveToken() {
  setToken(token.value);
  message.value = "令牌已保存在本机浏览器存储中。";
}
onMounted(load);
</script>

<template>
  <section class="panel">
    <h2>系统设置</h2>
    <p>服务只绑定本机回环地址，不上传聊天内容，也不提供自动发消息。</p>
    <el-form label-width="140px">
      <el-form-item label="时区"><el-input v-model="form.timezone" /></el-form-item>
      <el-form-item label="保留天数"><el-input v-model="form.retention_days" placeholder="留空表示不自动删除" /></el-form-item>
      <el-form-item label="额外停用词"><el-input v-model="form.extra_stopwords" /></el-form-item>
      <el-form-item label="用户词典"><el-input v-model="form.user_dict" type="textarea" /></el-form-item>
      <el-form-item label="讨论间隔（分钟）"><el-input v-model="form.segment_gap_minutes" /></el-form-item>
      <el-form-item label="冷场阈值（分钟）"><el-input v-model="form.silence_gap_minutes" /></el-form-item>
      <el-form-item label="静默开始"><el-input v-model="form.quiet_start" placeholder="22:00" /></el-form-item>
      <el-form-item label="静默结束"><el-input v-model="form.quiet_end" placeholder="08:00" /></el-form-item>
      <el-form-item label="浏览器令牌"><el-input v-model="token" type="password" show-password /></el-form-item>
    </el-form>
    <el-button type="primary" @click="save">保存设置</el-button>
    <el-button @click="saveToken">保存令牌</el-button>
    <el-button @click="backup">创建备份</el-button>
    <p>{{ message }}</p>
    <h3>备份</h3>
    <el-empty v-if="!backups.length" description="还没有备份" />
    <ul v-else>
      <li v-for="item in backups" :key="item.filename">{{ item.filename }} <el-button link @click="restore(item.filename)">恢复</el-button></li>
    </ul>
    <h3>诊断</h3>
    <p>版本 {{ form.version }} · 口径 {{ form.algorithm_version }} · 分词 {{ form.tokenizer_version }} · 绑定 {{ form.bind }} · 遥测 {{ form.telemetry ? "开" : "关" }}</p>
  </section>
</template>
