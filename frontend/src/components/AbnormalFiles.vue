<script setup>
import { ref } from 'vue'
import { Paperclip, X, FileText } from '@lucide/vue'
import { ui, previewFile, attachmentUrl } from '../operations'
const picker = ref(null),
  error = ref('')
const box = ui.abFiles
function add(files) {
  error.value = ''
  for (const f of files) {
    if (f.size > 20 * 1024 ** 2) {
      error.value = f.name + ' 超过 20 MB，未添加'
      continue
    }
    if (box.drafts.reduce((n, x) => n + x.size, 0) + f.size > 60 * 1024 ** 2) {
      error.value = '本次上传合计不能超过 60 MB'
      break
    }
    box.drafts.push(f)
  }
}
function onSelect(e) {
  add(e.target.files)
  e.target.value = ''
}
function paste(e) {
  if (e.clipboardData.files.length) {
    e.preventDefault()
    add(e.clipboardData.files)
  }
}
import { onMounted, onBeforeUnmount } from 'vue'
onMounted(() => document.addEventListener('paste', paste))
onBeforeUnmount(() => document.removeEventListener('paste', paste))
</script>
<template>
  <div class="form-sec evidence">
    <h4>图片与附件</h4>
    <input
      id="ab_files"
      hidden
      type="file"
      multiple
      ref="picker"
      @change="onSelect"
    />
    <button
      type="button"
      class="drop-zone"
      @click="picker.click()"
      @dragover.prevent
      @drop.prevent="add($event.dataTransfer.files)"
    >
      <Paperclip :size="16" />选择图片或附件<span>可多选、拖入或粘贴截图</span>
    </button>
    <small>单个文件最多 20 MB，本次合计最多 60 MB，点击保存后上传。</small>
    <div v-if="error" role="alert">{{ error }}</div>
    <div
      v-for="(f, i) in [...box.saved, ...box.drafts]"
      :key="f.id || 'draft' + i"
      class="evidence-row"
    >
      <FileText :size="16" /><button
        class="btn link filename"
        :title="f.name"
        @click="previewFile(f, 'abnormals', box.id)"
      >
        {{ f.name }}
      </button>
      <small>{{ f.id ? '已上传' : '待上传' }}</small>
      <button class="btn link" @click="previewFile(f, 'abnormals', box.id)">
        预览
      </button>
      <a
        v-if="f.id"
        :href="attachmentUrl('abnormals', box.id, f.id)"
        :download="f.name"
        >下载</a
      >
      <button
        v-else
        class="btn link"
        aria-label="移除待上传文件"
        @click="box.drafts.splice(i - box.saved.length, 1)"
      >
        <X :size="16" />
      </button>
    </div>
  </div>
</template>
<style>
.evidence .drop-zone {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  flex-wrap: wrap;
  border: 1px dashed #95b5ee;
  background: #f4f8ff;
  border-radius: 9px;
  width: 100%;
  padding: 15px;
  color: var(--blue);
}
.evidence small,
.drop-zone span {
  font-size: 12px;
  color: var(--sub);
}
.evidence > small {
  display: block;
  margin: 8px 0;
}
.evidence [role='alert'] {
  color: var(--bad);
}
.evidence-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 0;
  border-top: 1px solid var(--line);
}
.evidence-row .filename {
  flex: 1;
  text-align: left;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.evidence-row a {
  color: var(--blue);
  text-decoration: none;
}
</style>
