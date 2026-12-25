<script setup>
import { ref, computed } from 'vue'
import { ElConfigProvider, ElDatePicker } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/es/components/date-picker/style/css'
import { Clock3, CalendarDays } from '@lucide/vue'

const props = defineProps({ inputId: String, label: String, withTime: Boolean })
const value = defineModel({ type: String, default: '' })
const timed = ref(value.value ? value.value.length > 10 : props.withTime)
const format = computed(() => (timed.value ? 'YYYY-MM-DD HH:mm' : 'YYYY-MM-DD'))
const shortcuts = (
  props.withTime
    ? [
        ['现在', 0],
        ['昨天', -1],
        ['前天', -2],
      ]
    : [
        ['今天', 0],
        ['明天', 1],
        ['7 天后', 7],
        ['30 天后', 30],
      ]
).map(([text, days]) => ({
  text,
  value: () => {
    const d = new Date()
    d.setDate(d.getDate() + days)
    return d
  },
}))
const modeLabel = computed(() => (timed.value ? '只保留日期' : '添加时间'))
function changeMode() {
  timed.value = !timed.value
  if (!value.value) return
  const now = new Date()
  value.value =
    value.value.slice(0, 10) +
    (timed.value
      ? ' ' +
        String(now.getHours()).padStart(2, '0') +
        ':' +
        String(now.getMinutes()).padStart(2, '0')
      : '')
}
</script>
<template>
  <ElConfigProvider :locale="zhCn">
    <div class="business-date">
      <ElDatePicker
        :id="inputId"
        :key="format"
        :model-value="value"
        @update:model-value="value = $event || ''"
        :aria-label="label"
        :type="timed ? 'datetime' : 'date'"
        :format="format"
        :value-format="format"
        time-format="HH:mm"
        :shortcuts="shortcuts"
        :placeholder="timed ? '选择日期和时间' : '选择日期'"
        popper-class="business-calendar"
        :editable="true"
        clearable
      />
      <button
        type="button"
        class="toggle-time"
        :aria-label="modeLabel"
        :title="modeLabel"
        @click="changeMode"
      >
        <component :is="timed ? CalendarDays : Clock3" :size="16" />
      </button>
    </div>
  </ElConfigProvider>
</template>
<style>
.business-date,
.business-calendar {
  --el-color-primary: #215ddd;
  --el-font-family: inherit;
}
.business-date {
  display: flex;
  align-items: center;
  border-radius: 8px;
  background: white;
  box-shadow: inset 0 0 0 1px #cbd5e1;
}
.business-date:focus-within {
  box-shadow:
    inset 0 0 0 1px #215ddd,
    0 0 0 3px #215ddd15;
}
.business-date .el-date-editor.el-input {
  flex: 1;
  width: 0;
  min-width: 0;
  height: 37px;
}
.business-date .el-input__wrapper,
.business-date .el-input__wrapper:hover,
.business-date .el-input__wrapper.is-focus {
  box-shadow: none;
  background: none;
  padding: 0 3px 0 10px;
}
.business-date input.el-input__inner,
.business-calendar input.el-input__inner {
  margin: 0;
  padding: 0;
  border: none;
  box-shadow: none;
  outline: 0;
  background: none;
  height: 100%;
  font-size: 13px;
  min-width: 0;
}
.toggle-time {
  display: grid;
  place-items: center;
  flex: none;
  width: 30px;
  height: 30px;
  margin-right: 3px;
  padding: 0;
  border: 0;
  border-radius: 6px;
  background: none;
  color: #65748c;
}
.toggle-time:hover {
  color: #215ddd;
  background: #edf4ff;
}
.business-calendar.el-popper {
  z-index: 5000 !important;
  max-width: calc(100vw - 12px);
}
.business-calendar .el-picker-panel {
  max-width: 100%;
  border-radius: 10px;
}
.business-calendar .el-date-table th,
.business-calendar .el-date-table td {
  background: transparent;
  text-align: center;
  white-space: nowrap;
  border: none;
  padding: 3px 0;
}
.business-calendar .el-date-table tr:hover td {
  background: transparent;
}
.business-calendar .el-date-picker__time-header input {
  font-size: 12px;
}
@media (max-width: 480px) {
  .business-calendar .el-picker-panel__sidebar {
    position: static;
    display: flex;
    width: auto;
    padding: 4px 6px;
    border: 0;
  }
  .business-calendar .el-picker-panel__sidebar + .el-picker-panel__body {
    margin-left: 0;
    min-width: 0;
  }
  .business-calendar .el-picker-panel__shortcut {
    padding: 0 5px;
    text-align: center;
  }
  .business-calendar .el-picker-panel__content {
    width: auto;
    margin: 6px 12px;
  }
  .business-calendar .el-date-picker.has-sidebar {
    width: 320px;
  }
}
</style>
