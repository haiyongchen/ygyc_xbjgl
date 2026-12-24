<script setup>
import { ref } from 'vue'
import InputText from 'primevue/inputtext'
import Button from 'primevue/button'
import { Eye, EyeOff, UserRound, LockKeyhole } from '@lucide/vue'
import { login, ui } from '../operations'

const account = ref('')
const password = ref('')
const visible = ref(false)
const submitting = ref(false)
async function submit() {
  if (submitting.value) return
  submitting.value = true
  try {
    await login(account.value, password.value)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <main class="access" id="loginPage">
    <section class="entry">
      <form @submit.prevent="submit">
        <h1>登录阳光优采</h1>
        <p>询价与增品管理</p>
        <div class="credentials">
          <div class="control">
            <UserRound :size="19" aria-hidden="true" /><InputText
              id="loginAccount"
              aria-label="账号"
              placeholder="账号"
              autocomplete="username"
              v-model="account"
              required
            />
          </div>
          <div class="control">
            <LockKeyhole :size="19" aria-hidden="true" /><InputText
              id="loginPassword"
              aria-label="密码"
              placeholder="密码"
              :type="visible ? 'text' : 'password'"
              autocomplete="current-password"
              v-model="password"
              required
            />
            <button
              type="button"
              class="reveal"
              @click="visible = !visible"
              :aria-label="visible ? '隐藏密码' : '显示密码'"
            >
              <component :is="visible ? EyeOff : Eye" :size="18" />
            </button>
          </div>
        </div>
        <div id="loginErr" role="alert">{{ ui.error }}</div>
        <Button
          id="btnLogin"
          type="submit"
          label="登录"
          :loading="submitting"
        />
      </form>
    </section>
  </main>
</template>
<style scoped>
.access {
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: 32px 18px;
  font-family:
    -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'PingFang SC',
    'Microsoft YaHei UI', sans-serif;
  color: #1d1d1f;
  isolation: isolate;
  position: relative;
  overflow: hidden;
  background:
    radial-gradient(ellipse 56% 67% at 7% 12%, #d4e9ff, transparent 90%),
    radial-gradient(ellipse 65% 55% at 91% 94%, #cedcff, transparent 90%),
    #f6f8fc;
}
.access:before,
.access:after {
  content: '';
  position: absolute;
  z-index: -1;
  width: clamp(400px, 63vw, 1000px);
  height: clamp(360px, 68vh, 820px);
  border-radius: 50%;
  filter: blur(50px);
  pointer-events: none;
}
.access:before {
  right: 47%;
  bottom: 37%;
  background:
    radial-gradient(ellipse at 52% 56%, #69a3ffb8, transparent 59%),
    radial-gradient(ellipse at 37% 70%, #91e6ffba, transparent 52%);
  transform: rotate(-28deg);
}
.access:after {
  left: 45%;
  top: 39%;
  background:
    radial-gradient(ellipse at 40% 54%, #777bfc85, transparent 55%),
    radial-gradient(ellipse at 68% 24%, #97d2ffcf, transparent 55%);
  transform: rotate(-32deg);
}
.entry {
  width: min(100%, 430px);
  padding: 50px 42px 44px;
  border: 1px solid #ffffffed;
  border-radius: 34px;
  background: linear-gradient(135deg, #ffffffda, #ffffff91);
  backdrop-filter: blur(34px) saturate(135%);
  box-shadow:
    0 28px 75px #21467e18,
    0 3px 9px #21467e08,
    inset 0 1px 2px #fff;
}
h1 {
  font-size: 28px;
  line-height: 1.3;
  font-weight: 600;
  text-align: center;
  letter-spacing: -0.025em;
  margin: 0;
}
p {
  font-size: 14px;
  line-height: 1.6;
  text-align: center;
  color: #596274;
  margin: 9px 0 32px;
}
.credentials {
  border-radius: 16px;
  background: #ffffffc7;
  border: 1px solid #66789238;
  box-shadow: 0 1px 2px #18346005;
}
.control {
  position: relative;
  display: flex;
  align-items: center;
  color: #707988;
  border-radius: 15px 15px 0 0;
}
.control + .control {
  border-radius: 0 0 15px 15px;
}
.control + .control:before {
  content: '';
  position: absolute;
  left: 17px;
  right: 17px;
  top: 0;
  height: 1px;
  background: #dce2eb;
}
.control > svg {
  position: absolute;
  left: 17px;
  pointer-events: none;
  stroke-width: 1.6;
}
.control input {
  width: 100%;
  height: 55px;
  background: none;
  box-shadow: none;
  outline: none;
  border: 0;
  border-radius: inherit;
  padding: 0 46px;
  color: #1d1d1f;
  font: inherit;
  font-size: 16px;
}
.control input::placeholder {
  font-size: 15px;
  color: #727986;
}
.control:focus-within {
  box-shadow: 0 0 0 2px #0071e3;
  z-index: 1;
  color: #006bd6;
}
.reveal {
  display: grid;
  place-items: center;
  position: absolute;
  right: 6px;
  width: 42px;
  height: 42px;
  border: 0;
  border-radius: 50%;
  background: none;
  color: #676f7c;
}
.reveal:hover {
  color: #0071e3;
}
#loginErr {
  font-size: 13px;
  color: #ad2924;
  line-height: 20px;
  padding: 4px 2px;
  min-height: 28px;
}
#btnLogin {
  border: 0;
  border-radius: 999px;
  width: 100%;
  height: 49px;
  color: white;
  background: #0071e3;
  font-size: 16px;
  letter-spacing: 0.04em;
  box-shadow:
    0 3px 9px #0063c720,
    inset 0 1px 1px #ffffff40;
}
#btnLogin:hover {
  background: #0067d2;
}
#btnLogin:active {
  background: #005ab8;
}
@media (max-width: 500px) {
  .entry {
    padding: 40px 24px 32px;
    border-radius: 28px;
  }
  h1 {
    font-size: 25px;
  }
  .access:before {
    right: 15%;
  }
  .access:after {
    left: 15%;
  }
}
</style>
