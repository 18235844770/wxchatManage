import { defineStore } from "pinia";
import { api } from "../api/client";
import { addDays, localDate } from "../utils/format";

export interface GroupItem {
  id: string;
  external_id: string;
  name: string;
  enabled: boolean;
  authorization_status: string;
  coverage_start: number | null;
  coverage_end: number | null;
  sync_status: string;
  roster_completeness: string;
  roster_count: number | null;
}

export const useAppStore = defineStore("app", {
  state: () => ({
    timezone: "Asia/Shanghai",
    today: "",
    version: "",
    algorithm: "",
    start: "",
    endInclusive: "",
    groups: [] as GroupItem[],
    groupId: "",
    offline: false,
    syncLabel: "尚未同步",
  }),
  actions: {
    async bootstrap() {
      try {
        const system = await api<{ timezone: string; today: string; version: string; algorithm_version: string }>("/api/v1/system");
        this.timezone = system.timezone;
        this.today = system.today;
        this.version = system.version;
        this.algorithm = system.algorithm_version;
        if (!this.start) {
          this.endInclusive = system.today;
          this.start = addDays(system.today, -6);
        }
        this.offline = false;
        await this.loadGroups();
        this.alignRangeToCoverage();
        const jobs = await api<{ items: { status: string; ended_at: number | null }[] }>("/api/v1/sync/jobs?limit=1");
        const latest = jobs.items[0];
        this.syncLabel = latest ? `最近任务 ${latest.status}` : "没有同步任务";
      } catch {
        this.offline = true;
        this.syncLabel = "无法连接本地服务";
      }
    },
    async loadGroups() {
      const payload = await api<{ items: GroupItem[] }>("/api/v1/groups");
      this.groups = payload.items;
      if (!this.groupId && payload.items[0]) this.groupId = payload.items[0].id;
      if (this.groupId && !payload.items.some((item) => item.id === this.groupId)) this.groupId = payload.items[0]?.id || "";
    },
    alignRangeToCoverage() {
      const starts = this.groups.map((group) => group.coverage_start).filter((value): value is number => value != null);
      const ends = this.groups.map((group) => group.coverage_end).filter((value): value is number => value != null);
      if (!starts.length || !ends.length) return;
      const coveredStart = localDate(Math.min(...starts), this.timezone);
      const coveredEnd = localDate(Math.max(...ends), this.timezone);
      const outside = !this.start || this.endInclusive < coveredStart || this.start > coveredEnd;
      if (outside) {
        this.start = coveredStart;
        this.endInclusive = coveredEnd;
      }
    },
    rangeParams() {
      return { start: this.start, end: addDays(this.endInclusive, 1) };
    },
  },
});
