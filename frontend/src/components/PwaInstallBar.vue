<template>
  <transition name="pwa-slide">
    <div v-if="visible" class="pwa-bar" role="region" aria-label="安装应用到桌面">
      <div class="pwa-icon">运</div>
      <div class="pwa-info">
        <div class="pwa-title">安装「运维管理」到桌面</div>
        <div class="pwa-desc">{{ isIos ? '像原生 App 一样全屏快速打开' : '一键添加到手机主屏幕，使用更流畅' }}</div>
      </div>
      <el-button type="primary" size="small" @click="onInstall">{{ isIos ? '查看步骤' : '安装应用' }}</el-button>
      <button class="pwa-close" type="button" aria-label="关闭提示" @click="dismiss">×</button>
    </div>
  </transition>

  <el-dialog v-model="iosVisible" title="添加到 iPhone 主屏幕" width="min(360px, 90vw)" align-center>
    <div class="ios-steps">
      <div class="ios-step">
        <span class="ios-num">1</span>
        <span>点击 Safari 底部工具栏的<b>「分享」</b>按钮（方框向上箭头）</span>
      </div>
      <div class="ios-step">
        <span class="ios-num">2</span>
        <span>向下滑动菜单，选择<b>「添加到主屏幕」</b>，再点击右上角<b>「添加」</b></span>
      </div>
    </div>
    <template #footer>
      <el-button type="primary" style="width: 100%" @click="iosVisible = false">我知道了</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'

const DISMISS_KEY = 'ops_pwa_dismiss_until'
const DISMISS_DAYS = 7

const visible = ref(false)
const iosVisible = ref(false)
const isIos = ref(false)
let deferredPrompt = null

function isStandalone() {
  return window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true
}

function isDismissed() {
  const until = Number(localStorage.getItem(DISMISS_KEY) || 0)
  return until > Date.now()
}

function isMobileDevice() {
  return /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || '')
}

function onBeforeInstallPrompt(e) {
  e.preventDefault()
  deferredPrompt = e
  if (!isStandalone() && !isDismissed()) {
    isIos.value = false
    visible.value = true
  }
}

function onAppInstalled() {
  visible.value = false
  deferredPrompt = null
}

onMounted(() => {
  if (isStandalone() || isDismissed()) return
  const ua = navigator.userAgent || ''
  const ios = /iPhone|iPad|iPod/i.test(ua) && !window.MSStream
  isIos.value = ios
  window.addEventListener('beforeinstallprompt', onBeforeInstallPrompt)
  window.addEventListener('appinstalled', onAppInstalled)
  if (ios && isMobileDevice()) {
    visible.value = true
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeinstallprompt', onBeforeInstallPrompt)
  window.removeEventListener('appinstalled', onAppInstalled)
})

async function onInstall() {
  if (isIos.value || !deferredPrompt) {
    iosVisible.value = true
    return
  }
  deferredPrompt.prompt()
  try {
    const choice = await deferredPrompt.userChoice
    if (choice.outcome === 'accepted') {
      visible.value = false
    }
  } finally {
    deferredPrompt = null
  }
}

function dismiss() {
  visible.value = false
  localStorage.setItem(DISMISS_KEY, String(Date.now() + DISMISS_DAYS * 86400 * 1000))
}
</script>

<style scoped>
.pwa-bar {
  position: fixed;
  left: 12px;
  right: 12px;
  bottom: calc(12px + env(safe-area-inset-bottom, 0px));
  z-index: 2500;
  display: flex;
  align-items: center;
  gap: 10px;
  background: rgba(255, 255, 255, 0.96);
  backdrop-filter: blur(12px);
  border: 1px solid #dbe4f2;
  border-radius: 14px;
  padding: 10px 12px;
  box-shadow: 0 10px 28px rgba(31, 45, 61, 0.14);
}
.pwa-icon {
  flex: 0 0 36px;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: linear-gradient(135deg, #2f6feb, #5a90ff);
  color: #fff;
  font-weight: 700;
  font-size: 18px;
  display: grid;
  place-items: center;
}
.pwa-info {
  flex: 1;
  min-width: 0;
}
.pwa-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #1f2937;
}
.pwa-desc {
  font-size: 11.5px;
  color: #64748b;
  margin-top: 1px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pwa-close {
  flex: 0 0 auto;
  border: 0;
  background: transparent;
  color: #94a3b8;
  font-size: 20px;
  line-height: 1;
  padding: 0 2px;
  cursor: pointer;
}
.ios-steps {
  display: flex;
  flex-direction: column;
  gap: 12px;
  font-size: 13.5px;
  line-height: 1.6;
  color: #334155;
}
.ios-step {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}
.ios-num {
  flex: 0 0 22px;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #eaf1ff;
  color: #2f6feb;
  font-size: 12px;
  font-weight: 700;
  display: grid;
  place-items: center;
  margin-top: 1px;
}
.pwa-slide-enter-active,
.pwa-slide-leave-active {
  transition: transform 0.22s ease, opacity 0.22s ease;
}
.pwa-slide-enter-from,
.pwa-slide-leave-to {
  transform: translateY(18px);
  opacity: 0;
}
</style>
