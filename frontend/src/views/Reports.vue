<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">运维报表</h2>
        <div class="page-sub">{{ period === 'week' ? '周报' : '月报' }} · {{ data.label || '加载中' }}</div>
      </div>
      <div class="gap-8" style="flex-wrap: wrap">
        <el-radio-group v-model="period" @change="load">
          <el-radio-button value="week">周报</el-radio-button>
          <el-radio-button value="month">月报</el-radio-button>
        </el-radio-group>
        <el-button :icon="ArrowLeft" @click="shiftPeriod(-1)">{{ period === 'week' ? '上周' : '上月' }}</el-button>
        <el-date-picker
          v-model="anchor"
          type="date"
          value-format="YYYY-MM-DD"
          :clearable="false"
          style="width: 150px"
          @change="load"
        />
        <el-button :icon="ArrowRight" @click="shiftPeriod(1)">{{ period === 'week' ? '下周' : '下月' }}</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button :icon="Download" @click="exportExcel">导出 Excel</el-button>
      </div>
    </div>

    <div class="kpi-grid" v-loading="loading">
      <div class="kpi-card">
        <div class="kpi-label">新增工单</div>
        <div class="kpi-value">{{ s.created }}<small>单</small></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">已完成</div>
        <div class="kpi-value">{{ s.confirmed }}<small>单</small></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">平均响应</div>
        <div class="kpi-value">{{ s.avg_response_hours }}<small>小时</small></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">平均修复</div>
        <div class="kpi-value">{{ s.avg_repair_hours }}<small>小时</small></div>
      </div>
      <div v-if="s.avg_rating != null" class="kpi-card">
        <div class="kpi-label">服务评分</div>
        <div class="kpi-value">{{ s.avg_rating || '—' }}<small>/ 5</small></div>
      </div>
      <div class="kpi-card warn">
        <div class="kpi-label">超时未受理</div>
        <div class="kpi-value">{{ s.overdue_pending }}<small>单</small></div>
      </div>
    </div>

    <div class="two-col">
      <div class="section-card">
        <div class="card-title">工单状态分布</div>
        <div v-for="row in data.status" :key="row.status" class="bar-row">
          <span class="bar-label">{{ statusText(row.status) }}</span>
          <div class="bar-track"><div class="bar-fill" :style="{ width: pct(row.count, maxStatus) + '%' }" /></div>
          <span class="bar-num">{{ row.count }}</span>
        </div>
        <div v-if="!data.status?.length" class="empty-hint">本期暂无工单</div>
      </div>

      <div class="section-card">
        <div class="card-title">故障类型 Top 8</div>
        <div v-for="row in data.faults" :key="row.name" class="bar-row">
          <span class="bar-label">{{ row.name }}</span>
          <div class="bar-track"><div class="bar-fill blue" :style="{ width: pct(row.count, maxFault) + '%' }" /></div>
          <span class="bar-num">{{ row.count }}</span>
        </div>
        <div v-if="!data.faults?.length" class="empty-hint">本期暂无故障数据</div>
      </div>
    </div>

    <div class="section-card">
      <div class="card-title">
        <span>每日趋势</span>
        <span class="legend"><i class="dot created" />新增 <i class="dot done" />完成</span>
      </div>
      <div class="trend">
        <div v-for="d in data.trend" :key="d.date" class="trend-col">
          <div class="trend-bars">
            <div class="trend-bar created" :style="{ height: pct(d.created, maxTrend) + '%' }" :title="`新增 ${d.created}`" />
            <div class="trend-bar done" :style="{ height: pct(d.done, maxTrend) + '%' }" :title="`完成 ${d.done}`" />
          </div>
          <div class="trend-date">{{ d.date.slice(5) }}</div>
        </div>
      </div>
    </div>

    <div class="two-col">
      <div class="section-card">
        <div class="card-title">工程师工作量</div>
        <el-table class="desktop-table" :data="data.engineers" size="small">
          <el-table-column prop="name" label="工程师" min-width="90" />
          <el-table-column prop="assigned" label="接单" width="70" align="center" />
          <el-table-column prop="done" label="完成" width="70" align="center" />
          <el-table-column label="平均修复" width="100" align="right">
            <template #default="{ row }">{{ row.avg_hours }} h</template>
          </el-table-column>
        </el-table>
        <div class="m-card-list">
          <div v-for="r in data.engineers" :key="r.name" class="m-data-card">
            <div class="m-card-head"><span class="m-card-title">{{ r.name }}</span><span class="muted" style="font-size: 12px">平均 {{ r.avg_hours }} h</span></div>
            <div class="m-card-row"><span class="label">接单</span><span class="value">{{ r.assigned }} 单</span></div>
            <div class="m-card-row"><span class="label">完成</span><span class="value">{{ r.done }} 单</span></div>
          </div>
        </div>
        <div v-if="!data.engineers?.length" class="empty-hint">本期暂无处理记录</div>
      </div>

      <div class="section-card">
        <div class="card-title">报障房间 Top 8</div>
        <el-table class="desktop-table" :data="data.rooms" size="small">
          <el-table-column prop="location" label="房间" min-width="160" show-overflow-tooltip />
          <el-table-column label="等级" width="80" align="center">
            <template #default="{ row }">
              <el-tag size="small" effect="light" :type="row.importance === '核心' ? 'danger' : row.importance === '重要' ? 'warning' : 'info'">
                {{ row.importance }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="count" label="报障" width="70" align="center" />
        </el-table>
        <div class="m-card-list">
          <div v-for="r in data.rooms" :key="r.location" class="m-data-card">
            <div class="m-card-head">
              <span class="m-card-title" style="font-size: 13.5px">{{ r.location }}</span>
              <el-tag size="small" effect="light" :type="r.importance === '核心' ? 'danger' : r.importance === '重要' ? 'warning' : 'info'">{{ r.importance }}</el-tag>
            </div>
            <div class="m-card-row"><span class="label">报障</span><span class="value">{{ r.count }} 次</span></div>
          </div>
        </div>
        <div v-if="!data.rooms?.length" class="empty-hint">本期暂无报障</div>
      </div>
    </div>

    <div class="section-card">
      <div class="card-title">
        <span>物资领用统计</span>
        <span class="muted" style="font-size: 13px; font-weight: 400">
          库内估算费用：<b>¥{{ money(s.material_cost) }}</b>
        </span>
      </div>
      <el-table class="desktop-table" :data="data.materials" size="small">
        <el-table-column label="物资" min-width="180">
          <template #default="{ row }">
            <span>{{ row.name }}</span>
            <el-tag v-if="row.is_external" size="small" type="warning" effect="light" style="margin-left: 6px">库外</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="领用数量 / 次数" width="130" align="center">
          <template #default="{ row }">{{ row.qty }} {{ row.unit }}</template>
        </el-table-column>
        <el-table-column prop="tickets" label="关联工单" width="110" align="center" />
        <el-table-column label="估算费用" width="120" align="right">
          <template #default="{ row }">
            <span v-if="row.is_external" class="muted">—</span>
            <span v-else>¥{{ money(row.cost) }}</span>
          </template>
        </el-table-column>
      </el-table>
      <div class="m-card-list">
        <div v-for="(r, idx) in data.materials" :key="r.name + '-' + (r.is_external ? 'e' : 'i') + '-' + idx" class="m-data-card">
          <div class="m-card-head">
            <span class="m-card-title" style="font-size: 14px">
              {{ r.name }}
              <el-tag v-if="r.is_external" size="small" type="warning" effect="light" style="margin-left: 4px">库外</el-tag>
            </span>
            <span class="muted" style="font-size: 12px">{{ r.qty }} {{ r.unit }}</span>
          </div>
          <div class="m-card-row"><span class="label">关联工单</span><span class="value">{{ r.tickets }} 单</span></div>
          <div class="m-card-row"><span class="label">估算费用</span><span class="value">{{ r.is_external ? '—' : '¥' + money(r.cost) }}</span></div>
        </div>
      </div>
      <div v-if="!data.materials?.length" class="empty-hint">本期暂无物资领用</div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowLeft, ArrowRight, Download, Refresh } from '@element-plus/icons-vue'
import { api } from '../api'
import { money } from '../utils'

const period = ref('week')
const anchor = ref(localDate(new Date()))
const loading = ref(false)
const data = reactive({
  label: '', status: [], faults: [], engineers: [], rooms: [], materials: [], trend: [],
})
const s = computed(() => data.summary || {})

function localDate(d) {
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

const statusMap = {
  pending: '待受理', accepted: '已受理', processing: '处理中',
  pending_confirm: '待确认', confirmed: '已完成', cancelled: '已取消',
}
function statusText(v) { return statusMap[v] || v }
function pct(v, max) { return max > 0 ? Math.max(2, Math.round((v / max) * 100)) : 0 }
const maxStatus = computed(() => Math.max(1, ...(data.status || []).map((r) => r.count)))
const maxFault = computed(() => Math.max(1, ...(data.faults || []).map((r) => r.count)))
const maxTrend = computed(() => Math.max(1, ...(data.trend || []).flatMap((d) => [d.created, d.done])))

async function load() {
  loading.value = true
  try {
    const res = await api.reportSummary(period.value, anchor.value)
    Object.assign(data, {
      label: res.label,
      summary: res.summary,
      status: res.status,
      faults: res.faults,
      engineers: res.engineers,
      rooms: res.rooms,
      materials: res.materials,
      trend: res.trend,
    })
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function shiftPeriod(step) {
  const [y, m, d] = anchor.value.split('-').map(Number)
  const dt = new Date(y, m - 1, d)
  if (period.value === 'month') {
    dt.setDate(1)
    dt.setMonth(dt.getMonth() + step)
  } else {
    dt.setDate(dt.getDate() + step * 7)
  }
  anchor.value = localDate(dt)
  load()
}

function exportExcel() {
  const params = new URLSearchParams({ period: period.value, anchor: anchor.value })
  window.location.assign('/api/staff/reports/export.xlsx?' + params)
}

onMounted(load)
</script>

<style scoped>
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.kpi-card {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 14px 16px;
}
.kpi-card.warn .kpi-value { color: #e6a23c; }
.kpi-label { font-size: 12px; color: var(--ink-3); }
.kpi-value { margin-top: 6px; font-size: 26px; font-weight: 700; color: #2f6feb; }
.kpi-value small { margin-left: 3px; font-size: 12px; font-weight: 400; color: var(--ink-3); }
.bar-row { display: flex; align-items: center; gap: 10px; padding: 6px 0; font-size: 13px; }
.bar-label { width: 92px; flex: 0 0 auto; color: var(--ink-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bar-track { flex: 1; height: 10px; border-radius: 999px; background: #eef2f8; overflow: hidden; }
.bar-fill { height: 100%; border-radius: 999px; background: #f0a23c; }
.bar-fill.blue { background: #2f6feb; }
.bar-num { width: 32px; text-align: right; color: var(--ink-3); font-size: 12px; }
.trend { display: flex; align-items: flex-end; gap: 4px; height: 170px; padding-top: 8px; overflow-x: auto; }
.trend-col { flex: 1 0 22px; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; gap: 4px; }
.trend-bars { display: flex; align-items: flex-end; gap: 2px; height: 140px; width: 100%; justify-content: center; }
.trend-bar { width: 7px; min-height: 2px; border-radius: 2px 2px 0 0; }
.trend-bar.created { background: #2f6feb; }
.trend-bar.done { background: #46b37a; }
.trend-date { font-size: 9.5px; color: var(--ink-3); white-space: nowrap; }
.legend { font-size: 11px; color: var(--ink-3); font-weight: 400; display: inline-flex; align-items: center; gap: 4px; }
.dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-left: 8px; }
.dot.created { background: #2f6feb; }
.dot.done { background: #46b37a; }
@media (max-width: 1100px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 768px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .kpi-card { padding: 12px; }
  .kpi-value { font-size: 22px; }
  .bar-label { width: 76px; font-size: 12px; }
  .trend { height: 150px; }
  .trend-bars { height: 118px; }
}
</style>
