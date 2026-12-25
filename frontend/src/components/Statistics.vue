<script setup>
import { computed } from 'vue'
import RankBars from './RankBars.vue'
import { state } from '../operations'
const props = defineProps({ inquiry: Object, after: Object })
const first = computed(() => state.statTab === '询价增品')
const metrics = computed(() => {
  const { inquiry: i, after: a } = props
  return first.value
    ? [
        ['需求单', i.demandCount, '一条需求一张单', 'blue'],
        ['供应商报价', i.quoteCount, '报价明细行数', 'teal'],
        [
          '已选定 / 已下单',
          i.selected + ' / ' + i.ordered,
          '选定和下单转化',
          'gold',
        ],
        ['同参议价平均降幅', i.avgDrop, '按调价前、调价后计算', 'green'],
      ]
    : [
        ['异常订单', a.abnormalCount, '已登记', 'blue'],
        ['未闭环', a.openAb, '含处理中和已升级', 'gold'],
        ['已升级', a.upAb, '难以解决', 'red'],
        [
          '重复出现的问题点',
          a.repeat,
          '电商问题点 ' + a.issueCount + ' 条',
          'teal',
        ],
      ]
})
const rows = computed(() =>
  first.value ? props.inquiry.response : props.after.handle,
)
</script>
<template>
  <div class="stat-page">
    <div class="tabs">
      <button :class="{ on: first }" data-stat="询价增品">询价增品</button>
      <button :class="{ on: !first }" data-stat="售后">异常订单与问题点</button>
    </div>
    <div class="stat-body" :key="state.statTab">
      <div class="metrics">
        <div
          v-for="[label, value, hint, tone] in metrics"
          :key="label"
          class="metric"
          :class="tone"
        >
          <div class="k">{{ label }}</div>
          <div class="v">{{ value }}</div>
          <div class="s">{{ hint }}</div>
        </div>
      </div>
      <div v-if="first" class="two">
        <RankBars title="按专区" :pairs="inquiry.byZone" />
        <RankBars title="按获取人" :pairs="inquiry.byGetter" />
      </div>
      <div v-else class="two">
        <RankBars title="客诉分类" :pairs="after.cats" />
        <RankBars title="各电商问题点" :pairs="after.issues" />
      </div>
      <RankBars
        v-if="first"
        title="按供应商（报价次数）"
        :pairs="inquiry.bySup"
      />
      <div class="panel">
        <div class="panel-head">
          <h3>{{ first ? '响应时长' : '处理时长' }}</h3>
          <span class="note">{{
            first ? '登记到首家报价' : '下单到完结'
          }}</span>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th
                  v-for="label in first
                    ? ['需求单号', '登记时间', '首家报价', '响应时长']
                    : ['订单编号', '下单日期', '完结日期', '处理时长', '状态']"
                  :key="label"
                >
                  {{ label }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id">
                <td>{{ r.id }}</td>
                <td>{{ first ? r.time : r.date }}</td>
                <td>{{ first ? r.first : r.done }}</td>
                <td>{{ r.duration }}</td>
                <td v-if="!first">
                  <span
                    class="tag"
                    :class="
                      { 处理中: 'orange', 已升级: 'red', 已闭环: 'green' }[
                        r.status
                      ]
                    "
                    >{{ r.status }}</span
                  >
                </td>
              </tr>
              <tr v-if="!rows.length">
                <td class="empty" :colspan="first ? 4 : 5">
                  {{ first ? '暂无需求' : '暂无异常订单' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>
