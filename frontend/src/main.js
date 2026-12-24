import { createApp } from 'vue'
import './style.css'
import './workspace.css'
import App from './App.vue'

import PrimeVue from 'primevue/config'
import Aura from '@primeuix/themes/aura'
import { definePreset } from '@primeuix/themes'
const theme = definePreset(Aura, {
  semantic: {
    primary: {
      50: '#eff6ff',
      100: '#dbeafe',
      200: '#bfdbfe',
      300: '#93c5fd',
      400: '#60a5fa',
      500: '#215ddd',
      600: '#1848b5',
      700: '#153d98',
      800: '#193778',
      900: '#182f62',
      950: '#122041',
    },
    formField: { borderRadius: '8px', paddingX: '0.75rem', paddingY: '0.6rem' },
  },
})
createApp(App)
  .use(PrimeVue, {
    theme: { preset: theme, options: { darkModeSelector: false } },
    locale: {
      dayNames: '星期日 星期一 星期二 星期三 星期四 星期五 星期六'.split(' '),
      dayNamesShort: '周日 周一 周二 周三 周四 周五 周六'.split(' '),
      dayNamesMin: [...'日一二三四五六'],
      monthNames:
        '一月 二月 三月 四月 五月 六月 七月 八月 九月 十月 十一月 十二月'.split(
          ' ',
        ),
      monthNamesShort: Array.from({ length: 12 }, (_, i) => i + 1 + '月'),
      firstDayOfWeek: 1,
      today: '今天',
      clear: '清空',
      emptyMessage: '暂无选项',
      emptyFilterMessage: '未找到匹配的专区',
      aria: { close: '关闭' },
    },
  })
  .mount('#app')
