<script setup>
import { Search, Plus, Files, X } from '@lucide/vue'
import { computed } from 'vue'
import { state, TYPES } from '../operations'
const props = defineProps({ kind: String, rows: Array, page: Object })
const configs = {
  demand: [
    '需求',
    'btnNew',
    '登记需求',
    '一条需求一张单，报价按供应商一行',
    [
      '需求单号',
      '登记时间',
      '业务类型',
      '专区',
      '商品或清单',
      '需求单位',
      '获取人',
      '登记人',
      '报价家数',
      '进度',
    ],
    [
      'id',
      'time',
      'type',
      'zone',
      'goods',
      'unit',
      'getter',
      'owner',
      'quotes',
      'status',
    ],
  ],
  abnormal: [
    '异常订单',
    'btnNewAb',
    '登记异常订单',
    '状态和处理入口在右侧',
    [
      '订单编号',
      '下单日期',
      '专区',
      '采购单位',
      '供应商',
      '客诉分类',
      '登记人',
      '处理人',
      '处理状态',
      '是否升级',
      '完结日期',
    ],
    [
      'id',
      'date',
      'zone',
      'buyer',
      'sup',
      'cat',
      'owner',
      'lastBy',
      'status',
      'up',
      'done',
    ],
  ],
  issue: [
    '问题点',
    'btnNewIs',
    '登记问题点',
    '重复出现和状态分开标出',
    [
      '编号',
      '供应商',
      '关联订单',
      '问题详情',
      '处理方案',
      '解决时效及承诺',
      '登记人',
      '处理人',
      '是否重复出现',
      '状态',
    ],
    [
      'id',
      'sup',
      'order',
      'detail',
      'plan',
      'sla',
      'owner',
      'lastBy',
      'repeat',
      'status',
    ],
  ],
}
const [unit, createId, action, , headers, fields] = configs[props.kind]
const colors = {
  报价中: 'orange',
  已选定: 'blue',
  已下单: 'blue',
  已完成: 'green',
  处理中: 'orange',
  已闭环: 'green',
  已升级: 'red',
  整改中: 'orange',
}
const demand = computed(() => props.kind === 'demand')
function value(row, key) {
  if (key === 'quotes')
    return row.type === '本地供应商增品' ? '—' : row.quotes.length
  if (key === 'owner' && demand.value) return row.owner || row.getter
  if (key === 'lastBy') return row.lastBy || row.owner || '—'
  return row[key] || '—'
}
function clearSearch() {
  document.getElementById('kw').value = ''
  document.getElementById('btnSearch').click()
}
</script>
<template>
  <div class="list-panel" :class="kind + '-list'">
    <div class="filter-bar">
      <div v-if="demand" class="filter-block">
        <span class="fl">业务类型</span>
        <div class="tabs">
          <button
            v-for="type in ['全部', ...TYPES]"
            :key="type"
            :data-type="type"
            :class="{ on: state.typeFilter === type }"
          >
            {{ type
            }}<span class="chip-n">{{ page.typeCounts?.[type] ?? 0 }}</span>
          </button>
        </div>
      </div>
      <div class="tools">
        <div v-if="demand" class="searchbox">
          <Search :size="16" />
          <input
            id="kw"
            aria-label="关键词"
            placeholder="搜索单号、商品、单位或获取人"
            :value="state.kw"
          />
          <button v-if="state.kw" aria-label="清空搜索" @click="clearSearch">
            <X :size="15" />
          </button>
          <button class="btn" id="btnSearch">查询</button>
        </div>
        <div class="filter-block">
          <span class="fl">登记范围</span>
          <div class="mine">
            <button
              class="btn"
              :class="{ primary: !state.mineOnly }"
              data-mine="all"
            >
              全部记录
            </button>
            <button
              class="btn"
              :class="{ primary: state.mineOnly }"
              data-mine="mine"
            >
              只看我的
            </button>
          </div>
        </div>
        <div class="list-actions">
          <button class="btn primary" :id="createId">
            <Plus :size="17" />{{ action }}
          </button>
        </div>
      </div>
    </div>
    <div class="card">
      <table :class="{ 'issue-table': kind === 'issue' }">
        <thead>
          <tr>
            <th
              v-for="(title, i) in headers"
              :key="title"
              :class="{ 'col-status': fields[i] === 'status' }"
            >
              {{ title }}
            </th>
            <th class="col-op">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.id">
            <td
              v-for="key in fields"
              :key="key"
              :class="{ 'col-status': key === 'status' }"
            >
              <span v-if="key === 'type'" class="tag blue">{{ row.type }}</span>
              <span
                v-else-if="key === 'status'"
                class="tag"
                :class="colors[row.status]"
                >{{ row.status }}</span
              >
              <template v-else-if="key === 'up' || key === 'repeat'">
                <span v-if="row[key] === '是'" class="tag red">{{
                  key === 'up' ? '是' : '重复出现'
                }}</span><template v-else>否</template>
              </template>
              <template v-else>{{ value(row, key) }}</template>
            </td>
            <td class="col-op">
              <template v-if="demand"
                ><button class="btn link" :data-open="row.id">打开</button>
                <button class="btn link" :data-del="row.id">
                  删除
                </button></template
              >
              <button
                v-else-if="kind === 'abnormal'"
                class="btn link"
                :data-ab="row.id"
              >
                处理
              </button>
              <button v-else class="btn link" :data-is="row.id">处理</button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td :colspan="fields.length + 1" class="empty">
              <Files :size="36" stroke-width="1.4" /><strong
                >暂无{{ unit }}记录</strong
              ><span>{{
                state.kw ||
                state.mineOnly ||
                (demand && state.typeFilter !== '全部')
                  ? '可以尝试更换筛选条件'
                  : '点击右上角「' + action + '」开始登记'
              }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="pager">
      <span
        >共 <b>{{ page.total }}</b> 条{{ unit }}</span
      >
      <label
        >每页
        <select id="pageSize" :value="state.pageSize">
          <option v-for="n in [20, 50, 100]" :key="n" :value="n">
            {{ n }}
          </option>
        </select></label
      >
      <button class="btn" data-page="prev" :disabled="state.pageNo <= 1">
        上一页
      </button>
      <span
        >第 <b>{{ state.pageNo }}</b> / {{ page.pages }} 页</span
      >
      <button
        class="btn"
        data-page="next"
        :disabled="state.pageNo >= page.pages"
      >
        下一页
      </button>
      <label class="jump"
        >跳至
        <input id="pageJump" inputmode="numeric" :value="state.pageNo" />
        页</label
      >
      <button class="btn" id="btnJump">跳转</button>
    </div>
  </div>
</template>
