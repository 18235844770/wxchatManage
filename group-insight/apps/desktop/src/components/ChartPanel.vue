<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as echarts from "echarts";

const props = defineProps<{ option: Record<string, unknown> }>();
const el = ref<HTMLElement | null>(null);
let chart: echarts.ECharts | null = null;

function render() {
  if (!el.value) return;
  if (!chart) chart = echarts.init(el.value);
  chart.setOption(props.option as echarts.EChartsOption, true);
}

onMounted(render);
watch(() => props.option, render, { deep: true });
onBeforeUnmount(() => chart?.dispose());
</script>

<template>
  <div ref="el" class="chart"></div>
</template>
