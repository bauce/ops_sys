<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">工作台</h2>
        <div class="page-sub">今天 {{ today }} · 待受理 {{ stats.counts.pending || 0 }} 单</div>
      </div>
      <div class="gap-8">
        <el-button :icon="Refresh" @click="load">刷新</el-button>
        <el-button type="primary" plain :icon="EditPen" @click="openSelf">自主报障</el-button>
        <el-button v-if="canDispatch" :icon="Phone" @click="openManual">电话报障</el-button>
        <el-button type="primary" :icon="Plus" @click="$router.push('/admin/rooms')">生成二维码</el-button>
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
      <template #default>
        <el-button link type="warning" @click="$router.push('/admin/materials')">去查看</el-button>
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
        <div class="stat-label">待用户确认</div>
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
      <div class="stat-card">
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
              <span style="font-size: 12px; color: #2f6feb; white-space: nowrap">{{ row.expect_time || '立即上门' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="提交时间" width="104">
            <template #default="{ row }"><span class="muted" style="font-size: 12px; white-space: nowrap">{{ shortTime(row.created_at) }}</span></template>
          </el-table-column>
          <el-table-column label="操作" width="76" align="center">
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
            <div class="m-card-row"><span class="label">期望上门</span><span class="value" style="color: #2f6feb">{{ row.expect_time || '立即上门' }}</span></div>
            <div class="m-card-actions">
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

    <el-dialog v-model="manualVisible" title="电话报障代录" width="min(580px, 95vw)" align-center>
      <el-form label-position="top">
        <el-form-item label="故障设备" required>
          <el-input v-model="manual.device" placeholder="可点击下方常用设备，或直接输入设备名称" clearable />
          <div v-if="deviceItems.length" class="quick-chips" style="margin-top: 8px">
            <span
              v-for="d in deviceItems"
              :key="d.name"
              class="chip"
              :class="{ active: manual.device.trim() === d.name }"
              @click="pickManualDevice(d)"
            >{{ d.name }}</span>
          </div>
        </el-form-item>
        <el-form-item v-if="manualMatchedDevice && manualMatchedDevice.common_faults.length" label="常见故障现象（可多选，也可下方手填）">
          <div style="width: 100%">
            <div class="quick-chips" style="margin-bottom: 8px">
              <span
                v-for="f in manualMatchedDevice.common_faults"
                :key="f"
                class="chip"
                :class="{ active: manualSelectedFaults.includes(f) }"
                @click="toggleManualFault(f)"
              >{{ f }}</span>
            </div>
            <el-input
              v-model="manual.description"
              type="textarea"
              :rows="2"
              placeholder="补充说明或其他现象（选填）"
            />
          </div>
        </el-form-item>
        <el-form-item v-else label="故障描述">
          <el-input v-model="manual.description" type="textarea" :rows="2" placeholder="用户电话中描述的现象" />
        </el-form-item>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="故障类型" required>
              <el-select v-model="manual.fault_type" placeholder="请选择" style="width: 100%">
                <el-option v-for="t in faultTypes" :key="t" :label="t" :value="t" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="报障地点" required>
              <el-autocomplete
                v-model="manual.location"
                :fetch-suggestions="suggestRooms"
                placeholder="选择房间或直接输入地点"
                style="width: 100%"
                @select="onPickRoom"
                @input="manual.room_id = null"
              >
                <template #default="{ item }">
                  <span>{{ item.value }}</span>
                </template>
              </el-autocomplete>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="联系人" required>
              <el-input v-model="manual.contact_name" placeholder="来电人姓名" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="联系电话" required>
              <el-input v-model="manual.contact_phone" placeholder="来电号码" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="期待上门时间">
              <div style="width: 100%">
                <el-select v-model="manual.expect_mode" style="width: 100%">
                  <el-option label="立即上门" value="asap" />
                  <el-option label="指定时间" value="custom" />
                </el-select>
                <el-date-picker
                  v-if="manual.expect_mode === 'custom'"
                  v-model="manual.expect_time"
                  type="datetime"
                  placeholder="选择时间点"
                  format="YYYY-MM-DD HH:mm"
                  :disabled-date="disabledManualDate"
                  style="width: 100%; margin-top: 8px"
                />
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="指派处理人（可选，选中即派单）">
              <el-select v-model="manual.assignee_id" placeholder="稍后派单" clearable style="width: 100%">
                <el-option v-for="u in engineers" :key="u.id" :label="`${u.name}（${u.role_text}）`" :value="u.id" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <div class="muted" style="font-size: 12px">
          选择处理人后会立即派单并发送邮件提醒（需在系统设置中配置邮件）
        </div>
      </el-form>
      <template #footer>
        <el-button @click="manualVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="doManual">提交</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="selfVisible" title="自主报障录入" width="min(640px, 95vw)" align-center>
      <el-form label-position="top">
        <el-form-item label="关联设备台账（选填，选中后自动带出设备与地点）">
          <el-select
            v-model="selfForm.asset_id"
            filterable
            clearable
            placeholder="搜索资产编号、名称、型号或位置"
            style="width: 100%"
            :loading="assetsLoading"
            @change="onPickAsset"
          >
            <el-option
              v-for="a in assetOptions"
              :key="a.id"
              :label="`${a.code} · ${a.name}${a.brand_model ? ' (' + a.brand_model + ')' : ''}${a.location ? ' · ' + a.location : ''}`"
              :value="a.id"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="故障设备" required>
          <el-input v-model="selfForm.device" placeholder="可点击下方常用设备，或直接输入设备名称" clearable />
          <div v-if="deviceItems.length" class="quick-chips" style="margin-top: 8px">
            <span
              v-for="d in deviceItems"
              :key="d.name"
              class="chip"
              :class="{ active: selfForm.device.trim() === d.name }"
              @click="pickSelfDevice(d)"
            >{{ d.name }}</span>
          </div>
        </el-form-item>

        <el-form-item v-if="selfMatchedDevice && selfMatchedDevice.common_faults.length" label="常见故障现象（可多选，也可下方手填）">
          <div style="width: 100%">
            <div class="quick-chips" style="margin-bottom: 8px">
              <span
                v-for="f in selfMatchedDevice.common_faults"
                :key="f"
                class="chip"
                :class="{ active: selfSelectedFaults.includes(f) }"
                @click="toggleSelfFault(f)"
              >{{ f }}</span>
            </div>
            <el-input
              v-model="selfForm.description"
              type="textarea"
              :rows="2"
              maxlength="500"
              show-word-limit
              :placeholder="selfSelectedFaults.length ? '补充说明或其他现象（选填）' : '未找到对应现象时，请手动描述故障现象'"
            />
          </div>
        </el-form-item>

        <el-form-item v-else label="故障现象" required>
          <el-input
            v-model="selfForm.description"
            type="textarea"
            :rows="2"
            maxlength="500"
            show-word-limit
            placeholder="请描述发现的故障现象"
          />
        </el-form-item>

        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="故障类型" required>
              <el-select v-model="selfForm.fault_type" placeholder="请选择" style="width: 100%">
                <el-option v-for="t in faultTypes" :key="t" :label="t" :value="t" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="报障地点" required>
              <el-autocomplete
                v-model="selfForm.location"
                :fetch-suggestions="suggestRooms"
                placeholder="选择房间或直接输入地点"
                style="width: 100%"
                @select="onPickSelfRoom"
                @input="selfForm.room_id = null"
              >
                <template #default="{ item }">
                  <span>{{ item.value }}</span>
                </template>
              </el-autocomplete>
            </el-form-item>
          </el-col>
        </el-row>

        <el-form-item label="现场图片（选填，最多 6 张，单张不超过 10MB）">
          <div style="width: 100%">
            <div class="media-grid">
              <div v-for="(url, i) in selfForm.photos" :key="url + i" class="media-item">
                <img :src="url" alt="现场图片" />
                <span class="media-del" @click="selfForm.photos.splice(i, 1)">×</span>
              </div>
              <div v-if="selfForm.photos.length < 6" class="media-add" @click="pickSelfPhotos">
                <span class="plus">＋</span>
                <span>{{ uploadingPhoto ? '上传中...' : '上传图片' }}</span>
              </div>
            </div>
            <input
              ref="selfPhotoInput"
              type="file"
              accept="image/*"
              multiple
              style="display: none"
              @change="onSelfPhotos"
            />
          </div>
        </el-form-item>

        <el-form-item label="现场视频（选填，最多 2 个，支持 MP4/WebM/MOV，单个不超过 50MB）">
          <div style="width: 100%">
            <div class="media-grid">
              <div v-for="(url, i) in selfForm.videos" :key="url + i" class="video-item">
                <video :src="url" controls preload="metadata" playsinline class="self-video"></video>
                <span class="media-del" @click="selfForm.videos.splice(i, 1)">×</span>
              </div>
              <div v-if="selfForm.videos.length < 2" class="media-add" @click="pickSelfVideos">
                <span class="plus">＋</span>
                <span>{{ uploadingVideo ? '上传中...' : '上传视频' }}</span>
              </div>
            </div>
            <input
              ref="selfVideoInput"
              type="file"
              accept="video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov"
              multiple
              style="display: none"
              @change="onSelfVideos"
            />
          </div>
        </el-form-item>

        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="报障人">
              <el-input v-model="selfForm.contact_name" placeholder="默认当前登录人员" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="联系电话">
              <el-input v-model="selfForm.contact_phone" placeholder="选填，默认本人电话" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="期待上门时间">
              <div style="width: 100%">
                <el-select v-model="selfForm.expect_mode" style="width: 100%">
                  <el-option label="立即上门" value="asap" />
                  <el-option label="指定时间" value="custom" />
                </el-select>
                <el-date-picker
                  v-if="selfForm.expect_mode === 'custom'"
                  v-model="selfForm.expect_time"
                  type="datetime"
                  placeholder="选择时间点"
                  format="YYYY-MM-DD HH:mm"
                  :disabled-date="disabledManualDate"
                  style="width: 100%; margin-top: 8px"
                />
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item v-if="canDispatch" label="指派处理人（可选）">
              <el-select v-model="selfForm.assignee_id" placeholder="留空则待受理" clearable style="width: 100%">
                <el-option v-for="u in engineers" :key="u.id" :label="`${u.name}（${u.role_text}）`" :value="u.id" />
              </el-select>
            </el-form-item>
            <el-form-item v-else label="处理方式">
              <el-checkbox v-model="selfForm.take_self" style="margin-top: 4px">由我直接接单处理</el-checkbox>
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <template #footer>
        <el-button @click="selfVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="submitting"
          :disabled="uploadingPhoto || uploadingVideo"
          @click="doSelf"
        >提交报障</el-button>
      </template>
    </el-dialog>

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
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { EditPen, Phone, Plus, Refresh } from '@element-plus/icons-vue'
import { api } from '../api'
import { auth } from '../store'
import { canDispatch as canDispatchRole, shortTime } from '../utils'

const router = useRouter()
const stats = ref({
  counts: {}, today_new: 0, week_done: 0, avg_hours: 0, avg_rating: 0,
  low_stock: 0, top_rooms: [], fault_types: [],
})
const pending = ref([])
const engineers = ref([])
const faultTypes = ref([])
const deviceItems = ref([])
const rooms = ref([])
const assetOptions = ref([])
const assetsLoading = ref(false)
const canDispatch = computed(() => canDispatchRole(auth.staff))
const manualVisible = ref(false)
const manualSelectedFaults = ref([])
const manual = reactive({
  location: '', room_id: null, device: '', fault_type: '', description: '',
  contact_name: '', contact_phone: '', expect_mode: 'asap', expect_time: null,
  assignee_id: null,
})
const selfVisible = ref(false)
const selfSelectedFaults = ref([])
const selfPhotoInput = ref(null)
const selfVideoInput = ref(null)
const uploadingPhoto = ref(false)
const uploadingVideo = ref(false)
const selfForm = reactive({
  asset_id: null, location: '', room_id: null, device: '', fault_type: '',
  description: '', contact_name: '', contact_phone: '', expect_mode: 'asap',
  expect_time: null, photos: [], videos: [], assignee_id: null, take_self: false,
})
const manualMatchedDevice = computed(() => findMatchedDevice(manual.device))
const selfMatchedDevice = computed(() => findMatchedDevice(selfForm.device))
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
  loadMeta()
})

async function load() {
  try {
    const [ov, list, users] = await Promise.all([
      api.overview(),
      api.tickets({ status: 'pending', page_size: 8 }),
      api.users(),
    ])
    stats.value = ov
    pending.value = list.items
    engineers.value = users.items.filter((u) => u.active && (u.roles || [u.role]).includes('engineer'))
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function goDetail(row) {
  router.push({ path: '/admin/tickets', query: { open: row.id } })
}

async function loadMeta() {
  try {
    const meta = await api.meta()
    faultTypes.value = meta.fault_types
    deviceItems.value = meta.device_items || []
    rooms.value = meta.rooms
  } catch (e) {
    /* ignore */
  }
}

async function loadAssetOptions() {
  if (assetOptions.value.length || assetsLoading.value) return
  assetsLoading.value = true
  try {
    const res = await api.assets({ page_size: 200 })
    assetOptions.value = res.items || []
  } catch (e) {
    /* ignore */
  } finally {
    assetsLoading.value = false
  }
}

function findMatchedDevice(name) {
  const clean = (name || '').trim()
  if (!clean) return null
  const exact = deviceItems.value.find((d) => d.name === clean)
  if (exact) return exact
  return deviceItems.value.find((d) => d.name && clean.includes(d.name)) || null
}

function pickManualDevice(item) {
  manual.device = item.name
  manualSelectedFaults.value = []
  manual.fault_type = item.default_fault_type || '其他'
}

function toggleManualFault(fault) {
  const idx = manualSelectedFaults.value.indexOf(fault)
  if (idx >= 0) manualSelectedFaults.value.splice(idx, 1)
  else manualSelectedFaults.value.push(fault)
}

function pickSelfDevice(item) {
  selfForm.device = item.name
  selfSelectedFaults.value = []
  selfForm.fault_type = item.default_fault_type || '其他'
}

function toggleSelfFault(fault) {
  const idx = selfSelectedFaults.value.indexOf(fault)
  if (idx >= 0) selfSelectedFaults.value.splice(idx, 1)
  else selfSelectedFaults.value.push(fault)
}

function onPickAsset(assetId) {
  if (!assetId) return
  const asset = assetOptions.value.find((a) => a.id === assetId)
  if (!asset) return
  selfForm.device = asset.name || selfForm.device
  selfForm.room_id = asset.room_id || null
  selfForm.location = asset.location || selfForm.location
  selfSelectedFaults.value = []
  const hit = findMatchedDevice(asset.name)
  if (hit && hit.default_fault_type) {
    selfForm.fault_type = hit.default_fault_type
  } else if (!selfForm.fault_type) {
    selfForm.fault_type = '其他'
  }
}

function onPickSelfRoom(item) {
  selfForm.room_id = item.id
  selfForm.location = item.value
}

function suggestRooms(query, cb) {
  const q = (query || '').toLowerCase()
  const list = rooms.value
    .filter((r) => !q || r.location.toLowerCase().includes(q))
    .map((r) => ({ value: r.location, id: r.id }))
  cb(list.slice(0, 10))
}

function onPickRoom(item) {
  manual.room_id = item.id
  manual.location = item.value
}

function pad2(n) {
  return String(n).padStart(2, '0')
}

function formatDateTime(value) {
  if (!value) return ''
  const d = new Date(value)
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`
}

function defaultExpectTime() {
  const now = new Date()
  const d = new Date(now)
  d.setSeconds(0, 0)
  const m = d.getMinutes()
  if (m < 30) d.setMinutes(30)
  else { d.setHours(d.getHours() + 1); d.setMinutes(0) }
  if (d <= now) d.setMinutes(d.getMinutes() + 30)
  if (d.getDate() !== now.getDate()) {
    const t = new Date(now)
    t.setDate(t.getDate() + 1)
    t.setHours(9, 0, 0, 0)
    return t
  }
  return d
}

function disabledManualDate(date) {
  const start = new Date()
  start.setHours(0, 0, 0, 0)
  return date < start
}

watch(
  () => manual.expect_mode,
  (mode) => {
    if (mode === 'custom' && !manual.expect_time) {
      manual.expect_time = defaultExpectTime()
    }
  }
)

watch(
  () => selfForm.expect_mode,
  (mode) => {
    if (mode === 'custom' && !selfForm.expect_time) {
      selfForm.expect_time = defaultExpectTime()
    }
  }
)

watch(
  () => manual.device,
  (val, oldVal) => {
    if ((val || '').trim() !== (oldVal || '').trim()) {
      manualSelectedFaults.value = []
      const hit = findMatchedDevice(val)
      if (hit && hit.default_fault_type) manual.fault_type = hit.default_fault_type
    }
  }
)

watch(
  () => selfForm.device,
  (val, oldVal) => {
    if ((val || '').trim() !== (oldVal || '').trim()) {
      selfSelectedFaults.value = []
      const hit = findMatchedDevice(val)
      if (hit && hit.default_fault_type) selfForm.fault_type = hit.default_fault_type
    }
  }
)

function openManual() {
  if (!faultTypes.value.length) loadMeta()
  manualSelectedFaults.value = []
  Object.assign(manual, {
    location: '', room_id: null, device: '', fault_type: '', description: '',
    contact_name: '', contact_phone: '', expect_mode: 'asap', expect_time: null,
    assignee_id: null,
  })
  manualVisible.value = true
}

function openSelf() {
  if (!faultTypes.value.length) loadMeta()
  loadAssetOptions()
  selfSelectedFaults.value = []
  Object.assign(selfForm, {
    asset_id: null,
    location: '',
    room_id: null,
    device: '',
    fault_type: '',
    description: '',
    contact_name: auth.staff?.name || '',
    contact_phone: auth.staff?.phone || '',
    expect_mode: 'asap',
    expect_time: null,
    photos: [],
    videos: [],
    assignee_id: null,
    take_self: false,
  })
  selfVisible.value = true
}

function pickSelfPhotos() {
  if (uploadingPhoto.value) return
  selfPhotoInput.value?.click()
}

function pickSelfVideos() {
  if (uploadingVideo.value) return
  selfVideoInput.value?.click()
}

async function onSelfPhotos(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  const remain = 6 - selfForm.photos.length
  if (remain <= 0 || !files.length) return
  uploadingPhoto.value = true
  try {
    for (const file of files.slice(0, remain)) {
      if (!file.type.startsWith('image/')) {
        ElMessage.warning('请选择图片文件')
        continue
      }
      if (file.size > 10 * 1024 * 1024) {
        ElMessage.warning(`图片「${file.name}」超过 10MB 限制`)
        continue
      }
      const res = await api.uploadTicketMedia(file)
      selfForm.photos.push(res.url)
    }
  } catch (e) {
    ElMessage.error(e.message || '图片上传失败')
  } finally {
    uploadingPhoto.value = false
  }
}

async function onSelfVideos(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  const remain = 2 - selfForm.videos.length
  if (remain <= 0 || !files.length) return
  uploadingVideo.value = true
  try {
    for (const file of files.slice(0, remain)) {
      if (file.size > 50 * 1024 * 1024) {
        ElMessage.warning(`视频「${file.name}」超过 50MB 限制`)
        continue
      }
      const res = await api.uploadTicketMedia(file)
      selfForm.videos.push(res.url)
    }
  } catch (e) {
    ElMessage.error(e.message || '视频上传失败')
  } finally {
    uploadingVideo.value = false
  }
}

function joinFaultDescription(selected, text) {
  const parts = []
  if (selected.length) parts.push(selected.join('、'))
  if ((text || '').trim()) parts.push(text.trim())
  return parts.join('；')
}

async function doManual() {
  if (!manual.location || !manual.device || !manual.fault_type || !manual.contact_name || !manual.contact_phone) {
    ElMessage.warning('请填写地点、设备、故障类型、联系人和电话')
    return
  }
  if (manual.expect_mode === 'custom') {
    if (!manual.expect_time) {
      ElMessage.warning('请选择指定的上门时间')
      return
    }
    if (new Date(manual.expect_time).getTime() < Date.now() - 60000) {
      ElMessage.warning('上门时间不能早于当前时间')
      return
    }
  }
  submitting.value = true
  try {
    const res = await api.manualTicket({
      room_id: manual.room_id,
      location_text: manual.location,
      device: manual.device,
      fault_type: manual.fault_type,
      description: joinFaultDescription(manualSelectedFaults.value, manual.description),
      contact_name: manual.contact_name,
      contact_phone: manual.contact_phone,
      expect_time: manual.expect_mode === 'asap'
        ? '立即上门'
        : (formatDateTime(manual.expect_time) || '立即上门'),
      assignee_id: manual.assignee_id || undefined,
    })
    ElMessage.success(`已代录 ${res.code}${res.assignee_name ? '，已派给 ' + res.assignee_name : ''}`)
    manualVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function doSelf() {
  const fullDesc = joinFaultDescription(selfSelectedFaults.value, selfForm.description)
  if (!selfForm.device.trim() || !selfForm.location.trim() || !selfForm.fault_type) {
    ElMessage.warning('请填写故障设备、故障类型和报障地点')
    return
  }
  if (!fullDesc) {
    ElMessage.warning('请选择常见故障现象或手动填写故障现象')
    return
  }
  if (selfForm.expect_mode === 'custom') {
    if (!selfForm.expect_time) {
      ElMessage.warning('请选择指定的上门时间')
      return
    }
    if (new Date(selfForm.expect_time).getTime() < Date.now() - 60000) {
      ElMessage.warning('上门时间不能早于当前时间')
      return
    }
  }
  submitting.value = true
  try {
    const assigneeIdVal = canDispatch.value
      ? (selfForm.assignee_id || undefined)
      : (selfForm.take_self ? auth.staff?.id : undefined)
    const res = await api.selfTicket({
      asset_id: selfForm.asset_id || undefined,
      room_id: selfForm.room_id,
      location_text: selfForm.location.trim(),
      device: selfForm.device.trim(),
      fault_type: selfForm.fault_type,
      description: fullDesc,
      contact_name: selfForm.contact_name.trim(),
      contact_phone: selfForm.contact_phone.trim(),
      expect_time: selfForm.expect_mode === 'asap'
        ? '立即上门'
        : (formatDateTime(selfForm.expect_time) || '立即上门'),
      photos: selfForm.photos,
      videos: selfForm.videos,
      assignee_id: assigneeIdVal,
    })
    ElMessage.success(`已提交 ${res.code}${res.assignee_name ? '，处理人：' + res.assignee_name : ''}`)
    selfVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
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
.chip.active {
  background: #eaf1ff;
  border-color: #2f6feb;
  color: #2f6feb;
  font-weight: 600;
}
.media-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.media-item {
  position: relative;
  width: 84px;
  height: 84px;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--line);
}
.media-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.video-item {
  position: relative;
  width: 190px;
  height: 112px;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--line);
  background: #000;
}
.self-video {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}
.media-del {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.6);
  color: #fff;
  display: grid;
  place-items: center;
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
}
.media-add {
  width: 84px;
  height: 84px;
  border-radius: 8px;
  border: 1px dashed #c7d2e5;
  background: #f8fafd;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  color: var(--ink-3);
  font-size: 12px;
  cursor: pointer;
}
.media-add:hover {
  border-color: var(--brand);
  color: var(--brand);
}
.media-add .plus {
  font-size: 20px;
  line-height: 1;
}
</style>
