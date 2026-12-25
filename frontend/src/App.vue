<script setup>
import AbnormalFiles from './components/AbnormalFiles.vue'
const FilePreview = defineAsyncComponent(
  () => import('./components/FilePreview.vue'),
)
import { defineAsyncComponent } from 'vue'
const BusinessDate = defineAsyncComponent(
  () => import('./components/BusinessDate.vue'),
)
const RecordEditor = defineAsyncComponent(
  () => import('./components/RecordEditor.vue'),
)
import {
  ClipboardList,
  PackageSearch,
  MessagesSquare,
  ChartNoAxesCombined,
  LogOut,
} from '@lucide/vue'
const icons = {
  demand: ClipboardList,
  abnormal: PackageSearch,
  issue: MessagesSquare,
  stat: ChartNoAxesCombined,
}
import { onMounted, onUnmounted } from 'vue'
import Statistics from './components/Statistics.vue'
import Login from './components/Login.vue'
import BusinessList from './components/BusinessList.vue'
import { ui, state, NAV, mount } from './operations'
const metrics = {
  demand: 'demands',
  abnormal: 'abnormalOpen',
  issue: 'issueRepeat',
}
let dispose
onMounted(() => {
  dispose = mount()
})
onUnmounted(() => dispose?.())
</script>
<template>
  <Login v-if="!ui.user" />
  <div class="app" v-else>
    <aside class="side">
      <div class="brand">
        <div><b>阳光优采</b><span>询价增品管理</span></div>
      </div>
      <small class="menu-label">工作台</small>
      <nav class="nav" id="nav">
        <button
          v-for="[key, label] in NAV"
          :key="key"
          :data-go="key"
          :class="{
            on:
              state.page === key ||
              (key === 'demand' && state.page === 'detail'),
          }"
        >
          <component :is="icons[key]" :size="18" />{{ label
          }}<span v-if="key !== 'stat'" class="cnt">{{
            ui.counts[metrics[key]]
          }}</span>
        </button>
      </nav>
      <div class="who" id="sideWho">
        <i>{{ ui.user.slice(-2) }}</i><span>{{ ui.user }}</span
        ><button title="退出登录" aria-label="退出登录" id="btnLogout">
          <LogOut :size="17" />
        </button>
      </div>
    </aside>
    <div class="main">
      <header class="top">
        <h1 id="pageTitle">{{ ui.title }}</h1>
      </header>
      <div class="content" id="view">
        <BusinessList v-if="ui.list" :key="ui.list.kind" v-bind="ui.list" />
        <Statistics v-else-if="ui.stats" v-bind="ui.stats" />
        <div v-else v-html="ui.html"></div>
      </div>
    </div>
  </div>
  <div class="mask" id="mask"><div class="dialog" id="dialog"></div></div>
  <div class="toast" id="toast"></div>
  <Teleport v-if="ui.legacyDate" :to="ui.legacyDate.target">
    <BusinessDate
      :key="ui.legacyDate.id"
      v-model="ui.legacyDate.value"
      :input-id="ui.legacyDate.id"
      :label="ui.legacyDate.label"
      with-time
    />
  </Teleport>
  <Teleport v-if="ui.abFiles" :to="ui.abFiles.target"
    ><AbnormalFiles
  /></Teleport>
  <FilePreview v-if="ui.preview && ui.user" />
  <RecordEditor v-if="ui.editor && ui.user" />
</template>
