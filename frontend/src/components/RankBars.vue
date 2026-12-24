<script setup>
import {computed} from 'vue'
const props = defineProps({ title:String, pairs:Array })
const rows = computed(() => [...props.pairs].sort((a,b) => b[1]-a[1]))
const max = computed(() => Math.max(1,...rows.value.map(r => r[1])))
const total = computed(() => rows.value.reduce((sum,r) => sum+r[1],0))
</script>
<template>
  <div class="panel">
    <div class="panel-head"><h3>{{ title }}</h3><span class="note">{{ rows.length }} 项</span></div>
    <div class="bars">
      <div v-for="([name,value],i) in rows" :key="name" class="bar-row">
        <span class="bar-rank" :class="{lead:i<3}">{{ i+1 }}</span>
        <span class="bar-name" :title="name">{{ name }}</span>
        <span class="track"><i :style="{width:Math.round(value/max*100)+'%'}"></i></span>
        <span class="bar-value">{{ value }}</span>
        <span class="bar-share">{{ total ? Math.round(value/total*100) : 0 }}%</span>
      </div>
      <div v-if="!rows.length" class="muted">暂无数据</div>
    </div>
  </div>
</template>
