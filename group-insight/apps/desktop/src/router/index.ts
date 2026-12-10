import { createRouter, createWebHistory } from "vue-router";
import MainLayout from "../layouts/MainLayout.vue";

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/",
      component: MainLayout,
      children: [
        { path: "", name: "overview", component: () => import("../views/Overview.vue") },
        { path: "groups", name: "groups", component: () => import("../views/Groups.vue") },
        { path: "groups/:id", name: "group", component: () => import("../views/GroupDetail.vue") },
        { path: "messages", name: "messages", component: () => import("../views/Messages.vue") },
        { path: "members", name: "members", component: () => import("../views/Members.vue") },
        { path: "words", name: "words", component: () => import("../views/Words.vue") },
        { path: "graph", name: "graph", component: () => import("../views/GraphView.vue") },
        { path: "compare", name: "compare", component: () => import("../views/Compare.vue") },
        { path: "reports", name: "reports", component: () => import("../views/Reports.vue") },
        { path: "settings", name: "settings", component: () => import("../views/Settings.vue") },
      ],
    },
  ],
});
