<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">工作台</h2>
        <div class="page-sub">今天 {{ today }} · 待受理 {{ stats.counts.pending || 0 }} 单</div>
      </div>
      <div class="gap-8">
        <el-button :icon="Refresh" @click="load">刷新</el-button>
        <el-button type="primary" plain :icon="EditPen" @click="createDialogs?.openSelf()">自主报障</el-button>
        <el-button v-if="canDispatch" :icon="Phone" @click="createDialogs?.openManual()">电话报障</el-button>
        <el-button v-if="canRoomManage" type="primary" :icon="Plus" @click="$router.push('/admin/rooms')">生成二维码</el-button>
      </div>
    </div>

    <el-alert
      v-if="stats.low_stock"
      type="warning"
      show-icon
      :closable="false"
      style="margin-bottom: 14px; border-radius: 10px"
      :title="`有 ${stats.low_stock} 种物资低于预警库存，请及时补充`"
    >
      <template v-if="canViewMaterials" #default>
        <el-button link type="warning" @click="$router.push({ path: '/admin/materials', query: { low_only: '1' } })">去查看</el-button>
      </template>
    </el-alert>

    <div class="stat-grid">
      <div class="stat-card accent" style="cursor: pointer" @click="$router.push('/admin/tickets')">
        <div class="stat-label">待受理</div>
        <div class="stat-value">{{ stats.counts.pending || 0 }}<small>单</small></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">处理中</div>
        <div class="stat-value">{{ (stats.counts.accepted || 0) + (stats.counts.processing || 0) }}<small>单</small></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">待确认</div>
        <div class="stat-value">{{ stats.counts.pending_confirm || 0 }}<small>单</small></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">今日新增</div>
        <div class="stat-value">{{ stats.today_new }}<small>单</small></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">近 7 天完成</div>
        <div class="stat-value">{{ stats.week_done }}<small>单</small></div>
      </div>
      <div class="stat-card">
        <div class="stat-label">平均处理时长</div>
        <div class="stat-value">{{ stats.avg_hours }}<small>小时</small></div>
      </div>
      <div v-if="stats.avg_rating != null" class="stat-card">
        <div class="stat-label">服务评分</div>
        <div class="stat-value">{{ stats.avg_rating || '—' }}<small>/ 5</small></div>
      </div>
    </div>

    <div class="two-col">
      <div class="section-card">
        <div class="card-title">
          <span>待受理工单</span>
          <el-button link type="primary" @click="$router.push('/admin/tickets')">全部工单 →</el-button>
        </div>
        <el-table class="desktop-table" :data="pending" size="default" @row-click="goDetail" style="cursor: pointer">
          <el-table-column prop="code" label="单号" width="134">
            <template #default="{ row }"><span class="mono" style="font-size: 12.5px">{{ row.code }}</span></template>
          </el-table-column>
          <el-table-column prop="location" label="地点" show-overflow-tooltip min-width="130" />
          <el-table-column prop="device" label="设备" show-overflow-tooltip min-width="100" />
          <el-table-column prop="contact_name" label="报障人" width="90" />
          <el-table-column label="期望上门" width="122">
            <template #default="{ row }">
              <span style="font-size: 12px; color: #2f6feb; white-space: nowrap">{{ row.expect_time || (row.source === 'self' ? '—' : '立即上门') }}</span>
            </template>
          </el-table-column>
          <el-table-column label="提交时间" width="104">
            <template #default="{ row }"><span class="muted" style="font-size: 12px; white-space: nowrap">{{ shortTime(row.created_at) }}</span></template>
          </el-table-column>
          <el-table-column v-if="canDispatch" label="操作" width="76" align="center">
            <template #default="{ row }">
              <el-button type="primary" size="small" @click.stop="openAccept(row)">受理</el-button>
            </template>
          </el-table-column>
          <template #empty><div class="empty-hint">暂无待受理工单</div></template>
        </el-table>

        <div class="m-card-list">
          <div v-for="row in pending" :key="row.id" class="m-data-card" @click="goDetail(row)">
            <div class="m-card-head">
              <span class="mono" style="font-size: 11.5px; color: var(--ink-3)">{{ row.code }}</span>
              <el-tag size="small" type="warning" effect="light">{{ row.status_text || '待受理' }}</el-tag>
            </div>
            <div class="m-card-title">{{ row.device }}</div>
            <div class="m-card-sub">{{ row.location }}</div>
            <div class="m-card-row"><span class="label">报障人</span><span class="value">{{ row.contact_name }}</span></div>
            <div class="m-card-row"><span class="label">期望上门</span><span class="value" style="color: #2f6feb">{{ row.expect_time || (row.source === 'self' ? '—' : '立即上门') }}</span></div>
            <div v-if="canDispatch" class="m-card-actions">
              <el-button size="small" type="primary" @click.stop="openAccept(row)">受理</el-button>
            </div>
          </div>
          <div v-if="!pending.length" class="empty-hint">暂无待受理工单</div>
        </div>
      </div>

      <div>
        <div class="section-card">
          <div class="card-title">近 30 天报障最多的地点</div>
          <div v-if="!stats.top_rooms?.length" class="empty-hint">暂无数据</div>
          <div v-for="(r, i) in stats.top_rooms" :key="i" class="rank-row">
            <span class="rank-no">{{ i + 1 }}</span>
            <span class="rank-name">{{ r.location }}</span>
            <div class="rank-bar">
              <div class="rank-bar-inner" :style="{ width: percent(r.c, maxRoom) + '%' }"></div>
            </div>
            <span class="muted rank-count">{{ r.c }} 次</span>
          </div>
        </div>

        <div class="section-card">
          <div class="card-title">故障类型分布</div>
          <div v-if="!stats.fault_types?.length" class="empty-hint">暂无数据</div>
          <div v-for="(f, i) in stats.fault_types" :key="i" class="rank-row">
            <span class="rank-name" style="flex: 1">{{ f.fault_type }}</span>
            <el-progress
              :percentage="percent(f.c, maxFault)"
              :show-text="false"
              :stroke-width="6"
              style="width: 90px"
              color="#67c23a"
            />
            <span class="muted" style="font-size: 12px; margin-left: 8px">{{ f.c }}</span>
          </div>
        </div>
      </div>
    </div>

    <ticket-create-dialogs ref="createDialogs" @created="load" />

    <el-dialog v-model="acceptVisible" title="受理工单" width="420px" align-center>
      <div v-if="accepting" class="muted" style="font-size: 13px; margin-bottom: 14px">
        {{ accepting.code }} · {{ accepting.location }} · {{ accepting.device }}
      </div>
      <el-form label-position="top">
        <el-form-item label="指派上门/处理人员">
          <el-select v-model="assigneeId" placeholder="可不指派，稍后再派" clearable style="width: 100%">
            <el-option v-for="u in engineers" :key="u.id" :label="`${u.name}（${u.role_text}）`" :value="u.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="acceptVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="doAccept">确认受理</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { EditPen, Phone, Plus, Refresh } from '@element-plus/icons-vue'
import { api } from '../api'
import { auth } from '../store'
import { can, canDispatch as canDispatchRole, shortTime } from '../utils'
import TicketCreateDialogs from '../components/TicketCreateDialogs.vue'

const router = useRouter()
const createDialogs = ref(null)
const stats = ref({
  counts: {}, today_new: 0, week_done: 0, avg_hours: 0, avg_rating: null,
  low_stock: 0, top_rooms: [], fault_types: [],
})
const pending = ref([])
const engineers = ref([])
const canDispatch = computed(() => canDispatchRole(auth.staff))
const canRoomManage = computed(() => can(auth.staff, 'room.manage'))
const canViewMaterials = computed(() =>
  can(auth.staff, 'material.view') || can(auth.staff, 'material.manage') || can(auth.staff, 'material.approve')
)
const acceptVisible = ref(false)
const accepting = ref(null)
const assigneeId = ref(null)
const submitting = ref(false)

const today = new Date().toLocaleDateString('zh-CN', {
  year: 'numeric', month: 'long', day: 'numeric', weekday: 'long',
})
const maxRoom = computed(() => Math.max(1, ...(stats.value.top_rooms || []).map((r) => r.c)))
const maxFault = computed(() => Math.max(1, ...(stats.value.fault_types || []).map((r) => r.c)))

function percent(v, max) {
  return Math.round((v / max) * 100)
}

onMounted(() => {
  load()
})

async function load() {
  try {
    const canSeeTickets =
      can(auth.staff, 'ticket.view') || can(auth.staff, 'ticket.dispatch') || can(auth.staff, 'ticket.handle')
    const [ov, list, users] = await Promise.all([
      api.overview(),
      canSeeTickets ? api.tickets({ status: 'pending', page_size: 8 }) : Promise.resolve({ items: [] }),
      api.users().catch(() => ({ items: [] })),
    ])
    stats.value = ov
    pending.value = list.items || []
    engineers.value = (users.items || []).filter((u) => u.active && (u.roles || [u.role]).includes('engineer'))
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function goDetail(row) {
  router.push({ path: '/admin/tickets', query: { open: row.id } })
}

function openAccept(row) {
  accepting.value = row
  assigneeId.value = null
  acceptVisible.value = true
}

async function doAccept() {
  submitting.value = true
  try {
    await api.acceptTicket(accepting.value.id, assigneeId.value || undefined)
    ElMessage.success('已受理')
    acceptVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.rank-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  font-size: 13px;
}
.rank-count {
  font-size: 12px;
  white-space: nowrap;
  flex: 0 0 auto;
}
.rank-no {
  width: 18px;
  height: 18px;
  border-radius: 5px;
  background: #f0f4fb;
  color: #7b8aa4;
  font-size: 11px;
  display: grid;
  place-items: center;
}
.rank-name {
  color: var(--ink-2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 130px;
}
.rank-bar {
  flex: 1;
  height: 6px;
  background: #eef2f8;
  border-radius: 999px;
  margin: 0 8px;
  overflow: hidden;
  min-width: 36px;
}
.rank-bar-inner {
  height: 100%;
  background: linear-gradient(90deg, #4f8cff, #2f6feb);
  border-radius: 999px;
  min-width: 4px;
  transition: width 0.3s;
}
</style>
