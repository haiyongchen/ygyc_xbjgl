<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import Dialog from 'primevue/dialog'
import Button from 'primevue/button'
import { Download, FileText, ZoomIn, ZoomOut } from '@lucide/vue'
import { ui, attachmentUrl } from '../operations'
const { file, kind, id } = ui.preview
const ext = file.name.split('.').pop().toLowerCase()
const imageTypes = {
  jpg: 'jpeg',
  jpeg: 'jpeg',
  png: 'png',
  webp: 'webp',
  gif: 'gif',
  bmp: 'bmp',
  avif: 'avif',
}
const image = Object.hasOwn(imageTypes, ext)
const url = ref(''),
  status = ref('加载中…'),
  text = ref(''),
  rows = ref([]),
  tabs = ref([]),
  sheet = ref(''),
  zoom = ref(1),
  notice = ref('')
const controller = new AbortController()
let blob, read
async function loadSheet() {
  status.value = '读取工作表…'
  try {
    const data = await read(blob, { sheet: sheet.value })
    rows.value = data
      .slice(0, 200)
      .map((row) =>
        row
          .slice(0, 40)
          .map((v) => (v instanceof Date ? v.toISOString().slice(0, 10) : v)),
      )
    notice.value =
      data.length > 200 || data.some((r) => r.length > 40)
        ? '仅预览前 200 行、40 列'
        : ''
    status.value = data.length ? '' : '该工作表为空'
  } catch {
    status.value = '工作表读取失败，请下载原文件查看'
  }
}
onMounted(async () => {
  try {
    if (file instanceof File) blob = file
    else {
      const res = await fetch(attachmentUrl(kind, id, file.id), {
        signal: controller.signal,
      })
      if (!res.ok) throw Error()
      blob = await res.blob()
    }
    if (controller.signal.aborted) return
    const mime = image
      ? 'image/' + imageTypes[ext]
      : ext === 'pdf'
        ? 'application/pdf'
        : 'application/octet-stream'
    blob = blob.slice(0, blob.size, mime)
    url.value = URL.createObjectURL(blob)
    status.value = ''
    if (image || ext === 'pdf') return
    if (['txt', 'csv', 'md', 'log', 'json'].includes(ext)) {
      text.value = await blob.slice(0, 512000).text()
      if (blob.size > 512000) notice.value = '仅预览前 500 KB'
      if (!text.value) status.value = '文件为空'
    } else if (ext === 'xlsx') {
      const library = await import('read-excel-file')
      read = library.default
      tabs.value = await library.readSheetNames(blob)
      sheet.value = tabs.value[0]
      await loadSheet()
    } else status.value = '此格式暂不支持在线预览，请下载查看'
  } catch {
    status.value = url.value
      ? '无法预览，请下载原文件查看'
      : '附件读取失败，请检查登录状态或文件是否存在'
  }
})
onBeforeUnmount(() => {
  controller.abort()
  if (url.value) URL.revokeObjectURL(url.value)
})
</script>
<template>
  <Dialog
    :visible="true"
    @update:visible="ui.preview = null"
    modal
    :draggable="false"
    class="file-view"
    :baseZIndex="6000"
    :header="file.name"
    :pt="{ pcCloseButton: { root: { 'aria-label': '关闭预览' } } }"
  >
    <div class="file-tools">
      <template v-if="image">
        <Button
          text
          size="small"
          aria-label="缩小"
          @click="zoom = Math.max(0.5, zoom - 0.25)"
          ><ZoomOut :size="17"
        /></Button>
        <button class="btn link" @click="zoom = 1">
          {{ Math.round(zoom * 100) }}%
        </button>
        <Button
          text
          size="small"
          aria-label="放大"
          @click="zoom = Math.min(4, zoom + 0.25)"
          ><ZoomIn :size="17"
        /></Button>
      </template>
      <select
        v-if="tabs.length"
        v-model="sheet"
        aria-label="工作表"
        @change="loadSheet"
      >
        <option v-for="tab in tabs" :key="tab">{{ tab }}</option>
      </select>
      <small>{{ notice }}</small>
      <a v-if="url" :href="url" :download="file.name"
        ><Download :size="15" />下载原件</a
      >
    </div>
    <div class="file-canvas">
      <div v-if="status" class="file-message">
        <FileText :size="28" />{{ status }}
      </div>
      <img
        v-else-if="image"
        :src="url"
        :alt="file.name"
        :style="{ width: zoom * 100 + '%', height: zoom * 100 + '%' }"
        @error="status = '图片无法显示，请下载查看'"
      />
      <iframe v-else-if="ext === 'pdf'" :src="url" title="PDF 预览" />
      <table v-else-if="rows.length">
        <tbody>
          <tr v-for="(row, i) in rows" :key="i">
            <td v-for="(v, j) in row" :key="j">{{ v }}</td>
          </tr>
        </tbody>
      </table>
      <pre v-else>{{ text }}</pre>
    </div>
  </Dialog>
</template>
<style>
.file-view.p-dialog {
  width: min(920px, 95vw);
  max-height: 94dvh;
}
.file-view .p-dialog-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 16px;
}
.file-view .p-dialog-header {
  padding: 16px 20px;
  border-bottom: 1px solid var(--line);
}
.file-tools,
.file-tools a,
.file-message {
  display: flex;
  align-items: center;
  gap: 8px;
}
.file-tools {
  min-height: 52px;
  flex-wrap: wrap;
  padding: 6px 0;
}
.file-tools select {
  max-width: 65%;
}
.file-tools a {
  margin-left: auto;
  color: var(--blue);
  text-decoration: none;
}
.file-canvas {
  height: 65dvh;
  background: #f4f7fc;
  overflow: auto;
  border-radius: 8px;
}
.file-canvas img,
.file-canvas iframe {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  border: 0;
  margin: auto;
}
.file-canvas pre {
  padding: 18px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.7;
}
.file-canvas td {
  background: white;
  white-space: pre-wrap;
  min-width: 100px;
  max-width: 350px;
  overflow-wrap: anywhere;
  border-right: 1px solid var(--line);
}
.file-canvas tr:first-child td {
  position: sticky;
  top: 0;
  background: #e9f1ff;
  font-weight: 600;
}
.file-message {
  height: 100%;
  flex-direction: column;
  justify-content: center;
  color: var(--sub);
}
</style>
