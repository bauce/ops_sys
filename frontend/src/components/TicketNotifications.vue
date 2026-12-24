<template>
  <el-badge :is-dot="unread" :hidden="!unread">
    <el-button link :icon="Bell" aria-label="工单提醒" title="工单提醒" @click="show" />
  </el-badge>
  <el-drawer v-model="visible" title="工单提醒" size="min(420px, 100vw)" append-to-body>
    <div class="toolbar">
      <span>最近办理动态</span>
      <el-button link type="primary" :loading="loading" @click="load()">刷新</el-button>
      <el-button link :disabled="!unread" @click="markRead">全部已读</el-button>
    </div>
    <el-alert v-if="failed" title="提醒加载失败，请刷新重试" type="warning" :closable="false" />
    <el-empty v-if="!items.length && !loading && !failed" description="暂无工单动态" />
    <button v-for="item in items" :key="item.id" class="event" :class="{ fresh: item.id > seen }"
            :disabled="!canView" @click="open(item)">
      <span class="heading"><strong>{{ item.device }} · {{ item.action }}</strong>
        <el-tag size="small" effect="plain">{{ item.status_text }}</el-tag>
      </span>
      <span class="meta">{{ item.code }} · {{ item.created_at }}</span>
    </button>
    <el-button v-if="more" text style="width: 100%" :loading="loading" @click="load(true)">加载更早动态</el-button>
  </el-drawer>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { Bell } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { auth } from '../store'
import { can } from '../utils'

const router = useRouter()
const staffId = computed(() => auth.staff?.id || null)
const storageKey = computed(() => (staffId.value ? `ops_notice_seen_${staffId.value}` : ''))
const seen = ref(0)
const visible = ref(false)
const loading = ref(false)
const failed = ref(false)
const items = ref([])
const more = ref(false)
const unread = computed(() => items.value[0]?.id > seen.value)
const canView = computed(() =>
  can(auth.staff, 'ticket.view') || can(auth.staff, 'ticket.dispatch') || can(auth.staff, 'ticket.handle')
)
let timer

async function load(older = false) {
  if (loading.value || !staffId.value) return
  loading.value = true
  try {
    const result = await api.notifications(older ? items.value.at(-1)?.id : undefined)
    items.value = older ? items.value.concat(result.items) : result.items
    more.value = result.more
    failed.value = false
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}
function show() {
  visible.value = true
  load()
}
function markRead() {
  if (!storageKey.value) return
  seen.value = items.value[0]?.id || 0
  localStorage.setItem(storageKey.value, String(seen.value))
}
function open(item) {
  visible.value = false
  router.push({ path: '/admin/tickets', query: { open: item.ticket_id, event: item.id, opened: Date.now() } })
}
watch(
  staffId,
  (id) => {
    items.value = []
    more.value = false
    failed.value = false
    if (!id) {
      seen.value = 0
      return
    }
    seen.value = Number(localStorage.getItem(`ops_notice_seen_${id}`)) || 0
    load()
  },
  { immediate: false }
)
onMounted(() => {
  if (staffId.value) {
    seen.value = Number(localStorage.getItem(storageKey.value)) || 0
    load()
  }
  timer = setInterval(() => {
    if (staffId.value && !visible.value && !document.hidden) load()
  }, 30000)
})
onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.toolbar, .heading { display: flex; align-items: center; gap: 10px; }
.toolbar { color: #64748b; font-size: 13px; margin-bottom: 12px; }
.toolbar span { margin-right: auto; }
.heading { justify-content: space-between; }
.event { width: 100%; background: white; padding: 15px 10px; border: 0; border-bottom: 1px solid #edf1f6; text-align: left; color: #243248; font: inherit; }
.event:enabled { cursor: pointer; }
.event.fresh { background: #f3f8ff; }
.event.fresh strong::before { content: '● '; color: #3478db; font-size: 11px; }
.event:enabled:hover { background: #e8f1ff; }
.meta { display: block; color: #64748b; margin-top: 7px; font-size: 12px; }
.el-button[aria-label] { font-size: 21px; }
</style>
