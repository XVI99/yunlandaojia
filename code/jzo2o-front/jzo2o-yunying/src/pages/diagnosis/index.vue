<template>
  <div class="diagnostic-page">
    <div v-if="status !== 'ready'" class="diagnostic-state" role="status">
      <h3>{{ status === 'checking' ? '正在连接诊断服务' : '诊断服务暂不可用' }}</h3>
      <p v-if="status === 'error'">暂时无法加载诊断工作台，请稍后重试。</p>
      <button v-if="status === 'error'" @click="connect">重新连接</button>
    </div>
    <iframe v-if="status === 'ready'" ref="panel" src="/diagnosis/" title="履约与 AI 故障诊断" @load="authenticate" />
  </div>
</template>
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { TOKEN_NAME } from '@/config/global'
const panel = ref<HTMLIFrameElement>()
const status = ref<'checking' | 'ready' | 'error'>('checking')
const authenticate = () => {
  panel.value?.contentWindow?.postMessage({ type: 'yunlan.session', token: localStorage.getItem(TOKEN_NAME) || '' }, window.location.origin)
}
const connect = async () => {
  status.value = 'checking'
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), 6000)
  try {
    const response = await fetch('/diagnosis/health', { signal: controller.signal, cache: 'no-store' })
    const health = await response.json()
    status.value = response.ok && health.status === 'UP' ? 'ready' : 'error'
  } catch {
    status.value = 'error'
  } finally { window.clearTimeout(timeout) }
}
onMounted(connect)
</script>
<style scoped>
.diagnostic-page{height:calc(100vh - 120px)}
iframe{border:0;width:100%;height:100%;border-radius:4px;background:#f7f7f7}
.diagnostic-state{padding:60px 24px;text-align:center;background:#fff;border-radius:4px;color:#666}
button{padding:10px 20px;border:0;border-radius:3px;background:#f74346;color:white;cursor:pointer}
</style>
