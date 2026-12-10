<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { api } from "../api/client";
import { useAppStore } from "../stores/app";

const store = useAppStore();
const router = useRouter();
const jobs = ref<any[]>([]);
const message = ref("");
const weflowId = ref("");
const weflow = ref({ base_url: "http://127.0.0.1:5031", access_token: "" });
const remoteGroups = ref<any[]>([]);
const selectedRemote = ref<string[]>([]);
const weflowStatus = ref("");
const loadingRemote = ref(false);

async function refresh() {
  await store.loadGroups();
  jobs.value = (await api<{ items: any[] }>("/api/v1/sync/jobs?limit=8")).items;
  const sources = (await api<{ items: any[] }>("/api/v1/sources")).items;
  const row = sources.find((item) => item.kind === "weflow") || sources.find((item) => item.kind === "file");
  if (row?.kind === "weflow") {
    weflowId.value = row.id;
    const cfg = row.config || {};
    weflow.value.base_url = cfg.base_url || "http://127.0.0.1:5031";
    weflow.value.access_token = "";
  }
}

async function saveWeflow() {
  const body = {
    kind: "weflow",
    display_name: "WeFlow",
    config: { base_url: weflow.value.base_url, access_token: weflow.value.access_token, contract: "weflow-http-api-v1" },
  };
  if (weflowId.value) {
    await api(`/api/v1/sources/${weflowId.value}`, {
      method: "PATCH",
      body: JSON.stringify({ config: body.config, enabled: true }),
    });
  } else {
    const created = await api<any>("/api/v1/sources", { method: "POST", body: JSON.stringify(body) });
    weflowId.value = created.id;
  }
  weflowStatus.value = "已保存本地连接配置。";
  if (weflow.value.access_token) weflow.value.access_token = "";
}

async function checkWeflow() {
  if (!weflowId.value) {
    await saveWeflow();
  }
  const health = await api<any>(`/api/v1/sources/${weflowId.value}/health`);
  weflowStatus.value = health.ok ? "WeFlow 已连接，可以拉取群列表。" : `WeFlow 状态：${health.status}`;
}

async function loadRemote() {
  if (!weflowId.value) {
    weflowStatus.value = "请先保存 WeFlow 地址和 API Token。";
    return;
  }
  loadingRemote.value = true;
  try {
    remoteGroups.value = (await api<{ items: any[] }>(`/api/v1/sources/${weflowId.value}/sessions`)).items;
    selectedRemote.value = remoteGroups.value.map((item) => item.id);
    weflowStatus.value = `读到 ${remoteGroups.value.length} 个群聊会话。勾选后再拉取。`;
  } catch (err) {
    weflowStatus.value = err instanceof Error ? err.message : "读取群列表失败";
  } finally {
    loadingRemote.value = false;
  }
}

async function pullWeflow() {
  if (!weflowId.value || !selectedRemote.value.length) return;
  const job = await api<any>(`/api/v1/sources/${weflowId.value}/pull`, {
    method: "POST",
    body: JSON.stringify({ authorize_groups: selectedRemote.value, session_ids: selectedRemote.value, wait: true }),
  });
  message.value = `WeFlow 拉取完成：新增 ${job.counters.inserted}，重复 ${job.counters.duplicated}，错误 ${job.counters.errors}`;
  await store.bootstrap();
  await refresh();
}

async function sample() {
  const job = await api<any>("/api/v1/imports/sample", { method: "POST" });
  message.value = `导入完成：新增 ${job.counters.inserted}，重复 ${job.counters.duplicated}，拒绝未授权 ${job.counters.rejected_unauthorized}`;
  await store.bootstrap();
  await refresh();
}

async function upload(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  const form = new FormData();
  form.set("file", file);
  if (selectedRemote.value.length) {
    form.set("authorize_groups", selectedRemote.value.join(","));
  } else {
    form.set("authorize_all", "true");
  }
  const job = await api<any>("/api/v1/imports?wait=true", { method: "POST", body: form });
  message.value = `文件导入：新增 ${job.counters.inserted}，错误 ${job.counters.errors}，拒绝未授权 ${job.counters.rejected_unauthorized}`;
  await store.bootstrap();
  await refresh();
}

async function toggle(row: { id: string; enabled: boolean }) {
  await api(`/api/v1/groups/${row.id}`, { method: "PATCH", body: JSON.stringify({ enabled: !row.enabled }) });
  await refresh();
}

async function revoke(id: string) {
  await api(`/api/v1/groups/${id}/permissions/revoke`, { method: "POST" });
  await refresh();
}

async function remove(id: string) {
  await api(`/api/v1/groups/${id}/data`, { method: "DELETE" });
  await refresh();
}

onMounted(refresh);
</script>

<template>
  <section class="panel">
    <h2>WeFlow 实际数据</h2>
    <p>在 WeFlow 设置里开启 API 服务（默认 <code>http://127.0.0.1:5031</code>），填写其中的访问令牌。GroupInsight 只读回环地址，不会把令牌写入日志。</p>
    <div style="display: flex; flex-wrap: wrap; gap: 8px; align-items: flex-end; margin-bottom: 12px">
      <el-input v-model="weflow.base_url" placeholder="http://127.0.0.1:5031" style="width: 260px" />
      <el-input v-model="weflow.access_token" type="password" show-password placeholder="WeFlow API Token" style="width: 220px" />
      <el-button @click="saveWeflow">保存连接</el-button>
      <el-button @click="checkWeflow">检测</el-button>
      <el-button type="primary" :loading="loadingRemote" @click="loadRemote">读取群列表</el-button>
      <el-button type="primary" :disabled="!selectedRemote.length" @click="pullWeflow">拉取选中群</el-button>
    </div>
    <p v-if="weflowStatus">{{ weflowStatus }}</p>
    <el-table v-if="remoteGroups.length" :data="remoteGroups" @selection-change="(rows: any[]) => (selectedRemote = rows.map((r) => r.id))">
      <el-table-column type="selection" width="48" />
      <el-table-column prop="name" label="群名称" />
      <el-table-column prop="id" label="会话 ID" />
      <el-table-column prop="message_count" label="消息约" width="100" />
    </el-table>
  </section>

  <section class="panel">
    <h2>文件导入</h2>
    <p>支持本项目的 JSONL/CSV、WeFlow 导出的 ChatLab JSON/JSONL，以及带 <code>meta/messages</code> 结构的文件。未勾选的群不会入库。</p>
    <div style="display: flex; gap: 8px; margin-bottom: 12px">
      <el-button @click="sample">导入合成样本</el-button>
      <label class="el-button">选择文件<input type="file" accept=".jsonl,.json,.csv,text/plain" hidden @change="upload" /></label>
    </div>
    <p v-if="message">{{ message }}</p>
  </section>

  <section class="panel">
    <h2>已授权的群</h2>
    <el-empty v-if="!store.groups.length" description="还没有已授权的群" />
    <el-table v-else :data="store.groups">
      <el-table-column prop="name" label="群" />
      <el-table-column prop="external_id" label="外部标识" />
      <el-table-column label="名单" width="140">
        <template #default="{ row }">{{ row.roster_completeness }} / {{ row.roster_count ?? "未知" }}</template>
      </el-table-column>
      <el-table-column label="采集" width="100">
        <template #default="{ row }">
          <el-button link @click="toggle(row)">{{ row.enabled ? "已开启" : "已暂停" }}</el-button>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="240">
        <template #default="{ row }">
          <el-button link @click="router.push(`/groups/${row.id}`)">分析</el-button>
          <el-button link @click="revoke(row.id)">撤销</el-button>
          <el-button link type="danger" @click="remove(row.id)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
  </section>

  <section class="panel">
    <h2>最近任务</h2>
    <el-table :data="jobs">
      <el-table-column prop="mode" label="方式" width="140" />
      <el-table-column prop="status" label="状态" width="120" />
      <el-table-column label="计数">
        <template #default="{ row }">新增 {{ row.counters.inserted || 0 }} / 重复 {{ row.counters.duplicated || 0 }} / 拒绝 {{ row.counters.rejected_unauthorized || 0 }}</template>
      </el-table-column>
    </el-table>
  </section>
</template>