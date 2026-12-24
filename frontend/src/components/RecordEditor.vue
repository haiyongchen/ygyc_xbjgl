<script setup>
import { computed, reactive, ref } from 'vue'
import Dialog from 'primevue/dialog'
import Button from 'primevue/button'
import InputText from 'primevue/inputtext'
import InputNumber from 'primevue/inputnumber'
import Select from 'primevue/select'
import DatePicker from 'primevue/datepicker'
import Message from 'primevue/message'
import { Paperclip, X } from '@lucide/vue'
import {
  ui,
  TYPES,
  api,
  uploadFiles,
  downloadAttach,
  finishRecord,
} from '../operations'

const { record, quote, zones, demandId } = ui.editor
const id = ref(record.id)
const title = quote ? '登记一家报价' : record.id ? '编辑需求主单' : '登记需求'
const busy = ref(false),
  error = ref(''),
  picker = ref(null),
  drafts = ref([]),
  removed = ref([])
const saved = ref([...(record.attachments || [])])
const zoneOptions =
  record.zone && !zones.includes(record.zone) ? [record.zone, ...zones] : zones
const f = reactive(
  quote
    ? { stock: '有货', push: '否' }
    : { type: '增参单个', real: '真实需求', urgency: '普通', ...record },
)
const originalDate = record.due || ''
const dateOnly = ref(originalDate.length === 10)
if (!quote)
  f.due = originalDate
    ? new Date(
        originalDate.replace(' ', 'T') + (dateOnly.value ? 'T00:00' : ''),
      )
    : null
for (const k of ['budget', 'qty', 'price', 'before', 'after'])
  f[k] = f[k] === '' || f[k] == null ? null : Number(f[k])
const fieldId = (k) =>
  (quote ? 'q_' : 'f_') + ({ category: 'cat', urgency: 'urg' }[k] || k)
const money = [
  ['before', '调价前报价', 'money'],
  ['after', '调价后报价', 'money'],
]
const groups = computed(() =>
  quote
    ? [
        [
          '供应商与供货',
          [
            ['sup', '供应商', 'text', '输入供应商名称'],
            ['stock', '供货状态', ['有货', '无货']],
            ['push', '是否推品', ['否', '是']],
          ],
        ],
        [
          '报价信息',
          [
            ['price', '含税报价', 'money'],
            ['valid', '报价有效期', 'date'],
            ['lead', '交期', 'text', '例如 3 天'],
          ],
        ],
        ['同参调价', money],
      ]
    : [
        [
          '业务信息',
          [
            ['type', '业务类型', TYPES],
            ['zone', '专区', zoneOptions],
            ['category', '品类', 'text', '输入品类'],
          ],
        ],
        [
          '需求内容',
          [
            ['goods', '商品或清单', 'text', '填写商品名称、规格或清单名称'],
            ['qty', '数量', 'number'],
            ['budget', '客户预算', 'money'],
            ['due', '交期', 'date'],
            ['unit', '需求单位或地址', 'text', '填写需求单位或收货地址'],
          ],
        ],
        [
          '登记信息',
          [
            ['getter', '获取人', 'readonly'],
            ['real', '需求真实度', ['真实需求', '一般需求']],
            ['urgency', '紧急度', ['普通', '紧急']],
          ],
        ],
        ...(f.type === '同参议价'
          ? [
              [
                '同参议价',
                [['origin', '原供应商', 'text', '输入供应商名称'], ...money],
              ],
            ]
          : []),
      ],
)
function formatDate(date) {
  if (!date) return ''
  const pad = (n) => String(n).padStart(2, '0')
  const day = [
    date.getFullYear(),
    pad(date.getMonth() + 1),
    pad(date.getDate()),
  ].join('-')
  return dateOnly.value
    ? day
    : day + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
}
function removeSaved(i) {
  removed.value.push(saved.value[i].id)
  saved.value.splice(i, 1)
}
function selectFiles(e) {
  error.value = ''
  for (const file of e.target.files) {
    if (file.size > 20 * 1024 * 1024)
      error.value = file.name + ' 超过 20 MB，未加入'
    else drafts.value.push(file)
  }
  e.target.value = ''
}
function close() {
  if (!busy.value) ui.editor = null
}
async function save() {
  if (busy.value) return
  error.value = ''
  if (!quote && !f.goods?.trim()) {
    error.value = '请填写商品或清单'
    document.getElementById('f_goods')?.focus()
    return
  }
  const body = {}
  for (const [, fields] of groups.value)
    for (const [key, , kind] of fields) {
      if (kind === 'readonly') continue
      body[key] =
        kind === 'date' ? formatDate(f[key]) : String(f[key] ?? '').trim()
    }
  if (!quote && f.type !== '同参议价' && record.type === f.type) {
    for (const k of ['origin', 'before', 'after']) body[k] = record[k] ?? ''
  }
  busy.value = true
  try {
    const base = '/api/demands'
    if (quote)
      await api(base + '/' + encodeURIComponent(demandId) + '/quotes', {
        method: 'POST',
        body,
      })
    else {
      const result = await api(
        base + (id.value ? '/' + encodeURIComponent(id.value) : ''),
        { method: id.value ? 'PUT' : 'POST', body },
      )
      id.value = result.demand.id
      if (f.type === '增参清单') {
        while (removed.value.length) {
          await api(
            base +
              '/' +
              encodeURIComponent(id.value) +
              '/attachments/' +
              removed.value[0],
            { method: 'DELETE' },
          )
          removed.value.shift()
        }
        while (drafts.value.length) {
          const file = drafts.value[0]
          const result = await uploadFiles(id.value, [file])
          if (result.demand) saved.value = result.demand.attachments
          drafts.value.shift()
        }
      }
    }
    await finishRecord(
      quote ? '报价已登记' : record.id ? '主单已保存' : '需求已登记',
    )
  } catch (e) {
    error.value =
      (id.value && !record.id ? '主单已保存，请重试附件操作。' : '') + e.message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Dialog
    :visible="true"
    @update:visible="(v) => !v && close()"
    modal
    :dismissableMask="false"
    :closeOnEscape="false"
    :closable="!busy"
    :draggable="false"
    :header="title"
    class="record-editor"
    :pt="{
      pcCloseButton: { root: { class: 'demand-close', 'aria-label': '关闭' } },
    }"
  >
    <section v-for="([heading, fields], i) of groups" :key="heading">
      <h3>
        <span>0{{ i + 1 }}</span
        >{{ heading }}
      </h3>
      <div class="record-fields">
        <div
          v-for="[k, label, kind, hint] of fields"
          :key="k"
          :class="{ wide: ['goods', 'unit'].includes(k) }"
        >
          <label :for="fieldId(k)"
            >{{ label }}<b v-if="k === 'goods'"> *</b></label
          >
          <Select
            v-if="Array.isArray(kind)"
            :inputId="fieldId(k)"
            v-model="f[k]"
            :options="kind"
            :filter="k === 'zone'"
            :showClear="k === 'zone'"
            filterPlaceholder="输入专区名称搜索"
            placeholder="请选择"
            fluid
          />
          <InputNumber
            v-else-if="kind === 'money' || kind === 'number'"
            v-model="f[k]"
            @input="f[k] = $event.value"
            :inputId="fieldId(k)"
            :min="0"
            :maxFractionDigits="8"
            locale="zh-CN"
            :suffix="kind === 'money' ? ' 元' : ''"
            placeholder="请输入"
            fluid
          />
          <DatePicker
            v-else-if="kind === 'date'"
            :inputId="fieldId(k)"
            v-model="f[k]"
            @update:modelValue="dateOnly = false"
            showIcon
            iconDisplay="input"
            showTime
            hourFormat="24"
            dateFormat="yy-mm-dd"
            showButtonBar
            :manualInput="false"
            placeholder="选择日期和时间"
            fluid
          />
          <InputText
            v-else-if="kind === 'readonly'"
            :id="fieldId(k)"
            :modelValue="record.getter || ui.user"
            readonly
            fluid
          />
          <InputText
            v-else
            :id="fieldId(k)"
            v-model="f[k]"
            :placeholder="hint"
            :invalid="k === 'goods' && !!error && !f.goods?.trim()"
            fluid
          />
          <small v-if="dateOnly && k === 'due'"
            >原记录仅有日期，未修改时保留原值</small
          >
        </div>
      </div>
    </section>
    <section v-if="!quote && f.type === '增参清单'">
      <h3><span>04</span>清单附件</h3>
      <input
        type="file"
        multiple
        hidden
        ref="picker"
        id="f_files"
        @change="selectFiles"
      />
      <Button size="small" outlined @click="picker.click()"
        ><Paperclip :size="15" />选择文件</Button
      >
      <small>每个文件最多 20 MB，保存后生效</small>
      <div class="file-row" v-for="(a, i) in saved" :key="a.id">
        <Button
          link
          :label="a.name"
          @click="downloadAttach(id, a.id, a.name)"
        /><Button
          text
          severity="danger"
          aria-label="移除附件"
          @click="removeSaved(i)"
          ><X :size="16"
        /></Button>
      </div>
      <div class="file-row" v-for="(a, i) in drafts" :key="i">
        {{ a.name
        }}<Button text aria-label="移除待上传附件" @click="drafts.splice(i, 1)"
          ><X :size="16"
        /></Button>
      </div>
    </section>
    <template #footer>
      <Message v-if="error" severity="error" variant="simple" size="small">{{
        error
      }}</Message>
      <Button
        label="取消"
        severity="secondary"
        outlined
        :disabled="busy"
        @click="close"
        data-close
      />
      <Button
        :id="quote ? 'saveQuote' : 'saveDemand'"
        :loading="busy"
        label="保存"
        @click="save"
      />
    </template>
  </Dialog>
</template>
<style>
.record-editor.p-dialog {
  width: min(850px, 94vw);
  max-height: 92dvh;
  border: 0;
  border-radius: 18px;
  overflow: hidden;
}
.record-editor .p-dialog-header,
.record-editor .p-dialog-footer {
  padding: 16px 24px;
  flex: none;
}
.record-editor .p-dialog-header {
  border-bottom: 1px solid var(--line);
}
.record-editor .p-dialog-footer {
  border-top: 1px solid var(--line);
  gap: 10px;
}
.record-editor .p-dialog-footer .p-button {
  min-width: 84px;
}
.record-editor .p-message {
  margin-right: auto;
}
.record-editor .p-dialog-content {
  padding: 0 24px;
}
.record-editor section {
  padding: 17px 0;
}
.record-editor section + section {
  border-top: 1px solid var(--line);
}
.record-editor h3 {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 15px;
  margin: 0 0 14px;
}
.record-editor h3 span {
  font: 600 12px/24px Arial;
  padding: 0 7px;
  color: var(--blue);
  background: var(--blue-bg);
  border-radius: 6px;
}
.record-fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px 18px;
}
.record-fields .wide {
  grid-column: 1/-1;
}
.record-fields label {
  display: block;
  color: var(--sub);
  font-size: 13px;
  margin-bottom: 6px;
}
.record-fields b {
  color: var(--bad);
}
.record-editor small {
  color: var(--muted);
}
.record-editor .file-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  overflow-wrap: anywhere;
}
.record-editor #f_getter {
  background: #f4f7fc;
}
@media (max-height: 820px) {
  .record-editor section {
    padding: 11px 0;
  }
  .record-editor h3 {
    margin-bottom: 9px;
  }
  .record-fields {
    row-gap: 10px;
  }
  .record-editor .p-dialog-header,
  .record-editor .p-dialog-footer {
    padding-block: 11px;
  }
}
@media (max-width: 700px) {
  .record-fields {
    grid-template-columns: 1fr;
  }
  .record-editor .p-dialog-content {
    padding: 0 16px;
  }
  .record-editor .p-dialog-footer {
    flex-wrap: wrap;
  }
}
</style>
