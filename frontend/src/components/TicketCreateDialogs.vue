<template>
  <div>
    <!-- 电话报障代录 -->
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
                <el-option v-for="t in manualFaultTypes" :key="t" :label="t" :value="t" />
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

    <!-- 自主报障录入 -->
    <el-dialog v-model="selfVisible" title="自主报障录入" width="min(680px, 95vw)" align-center>
      <el-form label-position="top" class="self-form">
        <el-row :gutter="12">
          <el-col v-if="canViewAssets" :xs="24" :sm="12">
            <el-form-item label="关联设备台账（选填）">
              <el-select
                v-model="selfForm.asset_id"
                filterable
                remote
                reserve-keyword
                clearable
                :remote-method="searchAssets"
                placeholder="输入编号/名称/IP 搜索"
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
          </el-col>
          <el-col :xs="24" :sm="canViewAssets ? 12 : 24">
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

        <el-form-item label="故障设备" required>
          <el-input v-model="selfForm.device" placeholder="可点击下方常用设备，或直接输入设备名称" clearable />
          <div v-if="deviceItems.length" class="quick-chips compact-chips">
            <span
              v-for="d in deviceItems"
              :key="d.name"
              class="chip"
              :class="{ active: selfForm.device.trim() === d.name }"
              @click="pickSelfDevice(d)"
            >{{ d.name }}</span>
          </div>
        </el-form-item>

        <el-form-item v-if="selfMatchedDevice && selfMatchedDevice.common_faults.length" label="常见故障现象（可多选或手填）">
          <div style="width: 100%">
            <div class="quick-chips compact-chips" style="margin-bottom: 6px">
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
          <el-col :xs="24" :sm="12">
            <el-form-item label="现场图片（最多 6 张，≤10MB）">
              <div style="width: 100%">
                <div class="media-grid">
                  <div v-for="(url, i) in selfForm.photos" :key="url + i" class="media-item">
                    <img :src="url" alt="现场图片" />
                    <span class="media-del" @click="selfForm.photos.splice(i, 1)">×</span>
                  </div>
                  <div v-if="selfForm.photos.length < 6" class="media-add" @click="pickSelfPhotos">
                    <span class="plus">＋</span>
                    <span>{{ uploadingPhoto ? '上传中' : '图片' }}</span>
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
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="现场视频（最多 2 个，≤50MB）">
              <div style="width: 100%">
                <div class="media-grid">
                  <div v-for="(url, i) in selfForm.videos" :key="url + i" class="video-item">
                    <video :src="url" controls preload="metadata" playsinline class="self-video"></video>
                    <span class="media-del" @click="selfForm.videos.splice(i, 1)">×</span>
                  </div>
                  <div v-if="selfForm.videos.length < 2" class="media-add" @click="pickSelfVideos">
                    <span class="plus">＋</span>
                    <span>{{ uploadingVideo ? '上传中' : '视频' }}</span>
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
          </el-col>
        </el-row>

        <el-row :gutter="12">
          <el-col :xs="24" :sm="8">
            <el-form-item label="故障类型" required>
              <el-select v-model="selfForm.fault_type" placeholder="请选择" style="width: 100%">
                <el-option v-for="t in selfFaultTypes" :key="t" :label="t" :value="t" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="8">
            <el-form-item label="报障人" required>
              <el-select v-model="selfForm.reporter_staff_id" filterable placeholder="选择系统用户" style="width: 100%">
                <el-option v-for="u in allStaff" :key="u.id" :label="`${u.name}（${u.role_text}）`" :value="u.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="8">
            <el-form-item v-if="canDispatch" label="指派处理人（可选）">
              <el-select v-model="selfForm.assignee_id" placeholder="留空则待受理" clearable style="width: 100%">
                <el-option v-for="u in engineers" :key="u.id" :label="`${u.name}（${u.role_text}）`" :value="u.id" />
              </el-select>
            </el-form-item>
            <el-form-item v-else label="处理方式">
              <el-checkbox v-model="selfForm.take_self" style="margin-top: 2px">由我直接接单处理</el-checkbox>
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
        >提交记录</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import { auth } from '../store'
import { can, canDispatch as canDispatchRole } from '../utils'

const emit = defineEmits(['created'])

const canDispatch = computed(() => canDispatchRole(auth.staff))
const canViewAssets = computed(() => can(auth.staff, 'asset.view') || can(auth.staff, 'asset.manage'))

const allStaff = ref([])
const engineers = ref([])
const faultTypes = ref([])
const deviceItems = ref([])
const rooms = ref([])
const assetOptions = ref([])
const assetsLoading = ref(false)
let assetTimer = null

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
  description: '', reporter_staff_id: null, photos: [], videos: [],
  assignee_id: null, take_self: false,
})
const submitting = ref(false)

const manualMatchedDevice = computed(() => findMatchedDevice(manual.device))
const selfMatchedDevice = computed(() => findMatchedDevice(selfForm.device))
const manualFaultTypes = computed(() =>
  manualMatchedDevice.value?.fault_types?.length ? manualMatchedDevice.value.fault_types : faultTypes.value
)
const selfFaultTypes = computed(() =>
  selfMatchedDevice.value?.fault_types?.length ? selfMatchedDevice.value.fault_types : faultTypes.value
)

async function ensureMeta() {
  const tasks = []
  if (!faultTypes.value.length || !rooms.value.length) {
    tasks.push(
      api.meta().then((meta) => {
        faultTypes.value = meta.fault_types || []
        deviceItems.value = meta.device_items || []
        rooms.value = meta.rooms || []
      }).catch(() => {})
    )
  }
  if (!allStaff.value.length) {
    tasks.push(
      api.users().then((users) => {
        allStaff.value = users.items.filter((u) => u.active)
        engineers.value = allStaff.value.filter((u) => (u.roles || [u.role]).includes('engineer'))
      }).catch(() => {})
    )
  }
  await Promise.all(tasks)
}

function searchAssets(query = '') {
  if (!canViewAssets.value) return
  clearTimeout(assetTimer)
  assetTimer = setTimeout(async () => {
    assetsLoading.value = true
    try {
      const res = await api.assets({ keyword: query, page_size: 50 })
      assetOptions.value = res.items || []
    } catch (e) {
      assetOptions.value = []
    } finally {
      assetsLoading.value = false
    }
  }, 200)
}

function findMatchedDevice(name) {
  const clean = (name || '').trim()
  if (!clean) return null
  const exact = deviceItems.value.find((d) => d.name === clean)
  if (exact) return exact
  return deviceItems.value.find((d) => d.name && clean.includes(d.name)) || null
}

function applyDeviceFaultType(target, hit, forceDefault = false) {
  if (!hit) return
  if (hit.fault_types?.length) {
    if (forceDefault || !hit.fault_types.includes(target.fault_type)) {
      target.fault_type = hit.fault_types[0]
    }
  } else if (hit.default_fault_type) {
    target.fault_type = hit.default_fault_type
  } else if (forceDefault) {
    target.fault_type = '其他'
  }
}

function pickManualDevice(item) {
  manual.device = item.name
  manualSelectedFaults.value = []
  applyDeviceFaultType(manual, item, true)
}

function toggleManualFault(fault) {
  const idx = manualSelectedFaults.value.indexOf(fault)
  if (idx >= 0) manualSelectedFaults.value.splice(idx, 1)
  else manualSelectedFaults.value.push(fault)
}

function pickSelfDevice(item) {
  selfForm.device = item.name
  selfSelectedFaults.value = []
  applyDeviceFaultType(selfForm, item, true)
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
  if (hit) {
    applyDeviceFaultType(selfForm, hit, false)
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
  () => manual.device,
  (val, oldVal) => {
    if ((val || '').trim() !== (oldVal || '').trim()) {
      manualSelectedFaults.value = []
      applyDeviceFaultType(manual, findMatchedDevice(val), false)
    }
  }
)

watch(
  () => selfForm.device,
  (val, oldVal) => {
    if ((val || '').trim() !== (oldVal || '').trim()) {
      selfSelectedFaults.value = []
      applyDeviceFaultType(selfForm, findMatchedDevice(val), false)
    }
  }
)

async function openManual() {
  await ensureMeta()
  manualSelectedFaults.value = []
  Object.assign(manual, {
    location: '', room_id: null, device: '', fault_type: '', description: '',
    contact_name: '', contact_phone: '', expect_mode: 'asap', expect_time: null,
    assignee_id: null,
  })
  manualVisible.value = true
}

async function openSelf() {
  await ensureMeta()
  if (canViewAssets.value && !assetOptions.value.length) searchAssets('')
  selfSelectedFaults.value = []
  Object.assign(selfForm, {
    asset_id: null,
    location: '',
    room_id: null,
    device: '',
    fault_type: '',
    description: '',
    reporter_staff_id: auth.staff?.id || null,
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
    emit('created', res)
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
  if (!selfForm.reporter_staff_id) {
    ElMessage.warning('请选择报障人')
    return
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
      reporter_staff_id: selfForm.reporter_staff_id,
      photos: selfForm.photos,
      videos: selfForm.videos,
      assignee_id: assigneeIdVal,
    })
    ElMessage.success(`已提交 ${res.code}${res.assignee_name ? '，处理人：' + res.assignee_name : ''}`)
    selfVisible.value = false
    emit('created', res)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

defineExpose({ openManual, openSelf })
</script>

<style scoped>
.chip.active {
  background: #eaf1ff;
  border-color: #2f6feb;
  color: #2f6feb;
  font-weight: 600;
}
.self-form :deep(.el-form-item) {
  margin-bottom: 12px;
}
.self-form :deep(.el-form-item__label) {
  margin-bottom: 4px;
  line-height: 1.3;
  font-size: 12.5px;
}
.compact-chips {
  margin-top: 6px;
  gap: 6px;
}
.compact-chips .chip {
  padding: 3px 9px;
  font-size: 12px;
}
.media-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.media-item {
  position: relative;
  width: 62px;
  height: 62px;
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
  width: 112px;
  height: 62px;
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
  top: 2px;
  right: 2px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.62);
  color: #fff;
  display: grid;
  place-items: center;
  font-size: 12px;
  line-height: 1;
  cursor: pointer;
}
.media-add {
  width: 62px;
  height: 62px;
  border-radius: 8px;
  border: 1px dashed #c7d2e5;
  background: #f8fafd;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 1px;
  color: var(--ink-3);
  font-size: 11px;
  cursor: pointer;
}
.media-add:hover {
  border-color: var(--brand);
  color: var(--brand);
}
.media-add .plus {
  font-size: 18px;
  line-height: 1;
}
</style>
