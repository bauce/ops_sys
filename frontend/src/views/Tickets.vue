<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">工单管理</h2>
        <div class="page-sub">受理、派单、上门处理与结果登记</div>
      </div>
      <div class="gap-8" style="flex-wrap: wrap">
        <el-input
          v-model="keyword"
          placeholder="搜索单号 / 设备 / 地点 / 报障人"
          :prefix-icon="Search"
          clearable
          style="width: 240px"
          @keyup.enter="reload"
          @clear="reload"
        />
        <el-checkbox v-model="onlyMine" @change="reload">只看我的</el-checkbox>
        <el-button :icon="Refresh" @click="reload">刷新</el-button>
        <el-button type="primary" plain :icon="EditPen" @click="createDialogs?.openSelf()">自主报障</el-button>
        <el-button v-if="canDispatch" :icon="Phone" @click="createDialogs?.openManual()">电话报障</el-button>
        <el-button v-if="canExport" :icon="Download" @click="exportTickets">导出 Excel</el-button>
      </div>
    </div>

    <div class="section-card" style="padding-top: 8px">
      <el-tabs v-model="activeStatus" @tab-change="reload">
        <el-tab-pane label="全部" name="all" />
        <el-tab-pane label="待受理" name="pending" />
        <el-tab-pane label="处理中" name="accepted,processing" />
        <el-tab-pane label="待确认" name="pending_confirm" />
        <el-tab-pane label="已完成" name="confirmed" />
        <el-tab-pane label="已取消" name="cancelled" />
      </el-tabs>

      <div class="ticket-filters">
        <el-select v-model="filterSource" placeholder="全部来源" clearable style="width: 120px" @change="reload">
          <el-option label="扫码报障" value="qr" />
          <el-option label="电话代录" value="phone" />
          <el-option label="自主报障" value="self" />
        </el-select>
        <el-select v-model="filterAssignee" placeholder="全部处理人" clearable filterable style="width: 140px" @change="reload">
          <el-option v-for="u in engineers" :key="u.id" :label="u.name" :value="u.id" />
        </el-select>
        <el-select v-model="filterFaultType" placeholder="全部故障类型" clearable filterable style="width: 160px" @change="reload">
          <el-option v-for="t in faultTypes" :key="t" :label="t" :value="t" />
        </el-select>
        <el-date-picker
          v-model="dateRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          style="width: 250px"
          @change="reload"
        />
      </div>

      <el-table class="desktop-ticket-table" :data="items" v-loading="loading" @row-click="openTicket" style="cursor: pointer">
        <el-table-column prop="code" label="单号" width="150">
          <template #default="{ row }"><span class="mono" style="font-size: 12.5px">{{ row.code }}</span></template>
        </el-table-column>
        <el-table-column prop="location" label="报障地点" min-width="150" show-overflow-tooltip />
        <el-table-column label="设备 / 故障" min-width="170" show-overflow-tooltip>
          <template #default="{ row }">
            <div>{{ row.device }}</div>
            <div class="muted" style="font-size: 12px">
              {{ row.final_fault_type || row.fault_type }}
              <span v-if="row.final_fault_type && row.final_fault_type !== row.fault_type">（已修正）</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="报障人" width="120">
          <template #default="{ row }">
            <div>{{ row.contact_name }}</div>
            <div class="muted" style="font-size: 12px">{{ row.contact_phone }}</div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusMeta(row.status).type" size="small" effect="light">
              {{ row.status_text }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="期望上门" width="130">
          <template #default="{ row }">
            <span style="font-size: 12.5px" :style="{ color: row.expect_time === '立即上门' ? '#e6a23c' : (row.expect_time ? '#2f6feb' : 'var(--ink-3)') }">
              {{ row.expect_time || (row.source === 'self' ? '—' : '立即上门') }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="assignee_name" label="处理人" width="90">
          <template #default="{ row }">
            <span :class="{ muted: !row.assignee_name }">{{ row.assignee_name || '未指派' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="提交时间" width="130">
          <template #default="{ row }">
            <span class="muted" style="font-size: 12.5px">{{ fmtTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120" align="center">
          <template #default="{ row }">
            <el-button link type="primary" @click.stop="openTicket(row)">详情</el-button>
            <el-button
              v-if="row.status === 'pending_confirm' && canConfirm(row)"
              link
              type="success"
              @click.stop="openStaffConfirm(row)"
            >确认</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="empty-hint">没有符合条件的工单</div></template>
      </el-table>

      <div class="mobile-ticket-list" v-loading="loading">
        <div v-for="row in items" :key="row.id" class="m-ticket-card" @click="openTicket(row)">
          <div class="m-ticket-top">
            <span class="m-ticket-code">{{ row.code }}</span>
            <el-tag :type="statusMeta(row.status).type" size="small" effect="light">{{ row.status_text }}</el-tag>
          </div>
          <div class="m-ticket-device">{{ row.device }}</div>
          <div class="m-ticket-loc">{{ row.location }}</div>
          <div class="m-ticket-tags">
            <el-tag v-if="row.source === 'self'" size="small" effect="plain" type="success">自主报障</el-tag>
            <el-tag size="small" effect="plain" type="info">{{ row.final_fault_type || row.fault_type }}</el-tag>
            <el-tag v-if="row.expect_time === '立即上门'" size="small" effect="plain" type="warning">立即上门</el-tag>
            <el-tag v-else-if="row.expect_time" size="small" effect="plain">{{ row.expect_time }}</el-tag>
            <el-tag v-else-if="row.source !== 'self'" size="small" effect="plain" type="warning">立即上门</el-tag>
          </div>
          <div class="m-ticket-meta">
            <span>{{ row.contact_name }} · {{ row.contact_phone }}</span>
            <span>{{ row.assignee_name || '未指派' }} · {{ fmtTime(row.created_at) }}</span>
          </div>
          <div
            v-if="row.status === 'pending_confirm' && canConfirm(row)"
            style="margin-top: 8px; display: flex; justify-content: flex-end"
          >
            <el-button size="small" type="success" @click.stop="openStaffConfirm(row)">确认完成</el-button>
          </div>
        </div>
        <div v-if="!items.length && !loading" class="empty-hint">没有符合条件的工单</div>
      </div>

      <div style="display: flex; justify-content: flex-end; margin-top: 14px">
        <el-pagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="total, prev, pager, next"
          background
          @current-change="loadList"
        />
      </div>
    </div>

    <!-- 工单详情抽屉 -->
    <el-drawer v-model="drawerVisible" size="620px" :with-header="false" destroy-on-close>
      <el-button class="m-detail-close" circle :icon="Close" @click="drawerVisible = false" />
      <div v-if="detail" style="padding: 4px 4px 10px">
        <div class="detail-head">
          <div>
            <div style="font-size: 18px; font-weight: 700">{{ detail.device }}</div>
            <div class="detail-code">{{ detail.code }} · {{ fmtTime(detail.created_at) }}</div>
          </div>
          <div class="gap-8">
            <el-tag v-if="detail.source === 'phone'" type="info" effect="plain" size="large">电话代录</el-tag>
            <el-tag v-else-if="detail.source === 'self'" type="success" effect="plain" size="large">自主报障</el-tag>
            <el-tag :type="statusMeta(detail.status).type" effect="light" size="large">
              {{ detail.status_text }}
            </el-tag>
          </div>
        </div>

        <div class="info-grid">
          <div class="info-item">
            <div class="k">报障地点</div>
            <div class="v">
              {{ detail.location }}
              <el-tag
                v-if="detail.room_importance && detail.room_importance !== '普通'"
                size="small"
                effect="light"
                :type="detail.room_importance === '核心' ? 'danger' : 'warning'"
                style="margin-left: 6px"
              >{{ detail.room_importance }}</el-tag>
            </div>
          </div>
          <div class="info-item">
            <div class="k">故障类型</div>
            <div class="v">
              {{ detail.final_fault_type || detail.fault_type }}
              <span
                v-if="detail.final_fault_type && detail.final_fault_type !== detail.fault_type"
                class="muted"
                style="font-size: 12px; font-weight: 400"
              >（原报：{{ detail.fault_type }}）</span>
            </div>
          </div>
          <div class="info-item">
            <div class="k">报障人</div>
            <div class="v">{{ detail.contact_name }} · {{ detail.contact_phone }}</div>
          </div>
          <div class="info-item">
            <div class="k">处理人</div>
            <div class="v">{{ detail.assignee_name || '未指派' }}</div>
          </div>
          <div class="info-item">
            <div class="k">期望上门时间</div>
            <div class="v" :style="{ color: detail.expect_time ? '#2f6feb' : 'var(--ink-3)', fontWeight: detail.expect_time ? 600 : 400 }">
              {{ detail.expect_time || (detail.source === 'self' ? '—' : '立即上门') }}
            </div>
          </div>
          <div class="info-item">
            <div class="k">受理时间</div>
            <div class="v">{{ fmtTime(detail.accepted_at) }}</div>
          </div>
          <div class="info-item">
            <div class="k">完成时间</div>
            <div class="v">{{ fmtTime(detail.finished_at) }}</div>
          </div>
        </div>

        <template v-if="detail.asset">
          <div class="sub-label">{{ detail.asset_id ? '关联设备台账' : '历史设备信息' }}</div>
          <div class="asset-card">
            <div class="asset-head">
              <div>
                <span class="mono" style="font-size: 12px; color: var(--brand); margin-right: 6px">{{ detail.asset.code }}</span>
                <b>{{ detail.asset.name }}</b>
                <el-tag size="small" effect="light" style="margin-left: 6px">{{ detail.asset.status }}</el-tag>
              </div>
              <el-button
                link
                type="primary"
                size="small"
                v-if="detail.asset_id"
                @click="$router.push({ path: '/admin/assets', query: { keyword: detail.asset.code } })"
              >查看台账</el-button>
            </div>
            <div class="muted" style="font-size: 12.5px; margin-top: 4px">
              <span v-if="detail.asset.brand_model">{{ detail.asset.brand_model }}</span>
              <span v-if="detail.asset.brand_model && (detail.asset.location || detail.asset.rack_position)"> · </span>
              <span v-if="detail.asset.location">{{ detail.asset.location }}</span>
              <span v-if="detail.asset.rack_position"> {{ detail.asset.rack_position }}</span>
            </div>
          </div>
        </template>

        <template v-if="detail.description">
          <div class="sub-label">故障描述</div>
          <div class="note-box">{{ detail.description }}</div>
        </template>
        <template v-if="detail.photos?.length">
          <div class="sub-label">现场照片</div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap">
            <el-image
              v-for="(p, i) in detail.photos"
              :key="i"
              :src="p"
              :preview-src-list="detail.photos"
              :initial-index="i"
              fit="cover"
              style="width: 110px; height: 110px; border-radius: 8px; border: 1px solid var(--line)"
            />
          </div>
        </template>

        <template v-if="detail.videos?.length">
          <div class="sub-label">现场视频</div>
          <div class="video-list">
            <video
              v-for="(v, i) in detail.videos"
              :key="i"
              :src="v"
              controls
              preload="metadata"
              playsinline
              class="ticket-video"
            ></video>
          </div>
        </template>

        <template v-if="detail.fault_cause">
          <div class="sub-label">故障原因</div>
          <div class="note-box">{{ detail.fault_cause }}</div>
        </template>
        <template v-if="detail.solve_note">
          <div class="sub-label">处理说明</div>
          <div class="note-box">{{ detail.solve_note }}</div>
        </template>

        <template v-if="detail.solve_photos?.length">
          <div class="sub-label">处理现场照片</div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap">
            <el-image
              v-for="(p, i) in detail.solve_photos"
              :key="i"
              :src="p"
              :preview-src-list="detail.solve_photos"
              :initial-index="i"
              fit="cover"
              style="width: 100px; height: 100px; border-radius: 8px; border: 1px solid var(--line)"
            />
          </div>
        </template>

        <template v-if="detail.materials?.length">
          <div class="sub-label">领用物资</div>
          <el-table :data="detail.materials" size="small" border>
            <el-table-column label="物资" min-width="140">
              <template #default="{ row }">
                <span>{{ row.material_name }}</span>
                <el-tag v-if="row.is_external" size="small" type="warning" effect="light" style="margin-left: 6px">库外</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="spec" label="规格" show-overflow-tooltip />
            <el-table-column label="数量" width="90" align="center">
              <template #default="{ row }">{{ row.qty }} {{ row.unit }}</template>
            </el-table-column>
          </el-table>
        </template>

        <template v-if="detail.signature">
          <div class="sub-label">报障人签字</div>
          <img
            :src="detail.signature"
            alt="签名"
            style="max-width: 260px; max-height: 120px; padding: 6px; border: 1px solid var(--line); border-radius: 8px; background: #fff"
          />
        </template>

        <template v-if="detail.rating">
          <div class="sub-label">用户评价</div>
          <div class="gap-8">
            <el-rate :model-value="detail.rating" disabled />
            <span class="muted" style="font-size: 12.5px">{{ detail.confirm_comment }}</span>
          </div>
        </template>

        <div class="sub-label">处理进度</div>
        <el-timeline style="padding-left: 2px">
          <el-timeline-item
            v-for="(log, i) in detail.logs"
            :key="i"
            :timestamp="fmtTime(log.created_at)"
            placement="top"
            :color="i === detail.logs.length - 1 ? '#2f6feb' : '#c9d6ea'"
          >
            <div style="font-size: 13px; font-weight: 600">{{ log.action }}</div>
            <div class="muted" style="font-size: 12.5px">
              {{ log.actor }}<span v-if="log.note"> · {{ log.note }}</span>
            </div>
          </el-timeline-item>
        </el-timeline>

        <div class="drawer-actions">
          <template v-if="detail.status === 'pending' && canDispatch">
            <el-button type="primary" @click="openAssign()">受理并派单</el-button>
            <el-button @click="openAssign(true)">仅受理</el-button>
            <el-button type="danger" plain @click="closeVisible = true">关闭工单</el-button>
          </template>
          <template v-else-if="['accepted', 'processing'].includes(detail.status)">
            <el-button v-if="detail.status === 'accepted' && canHandle" @click="start">开始处理</el-button>
            <el-button v-if="canHandle" type="primary" @click="openFinish">提交处理结果</el-button>
            <el-button v-if="canDispatch" @click="openAssign()">改派</el-button>
            <el-button v-if="canDispatch" type="danger" plain @click="closeVisible = true">关闭工单</el-button>
          </template>
          <template v-else-if="detail.status === 'pending_confirm'">
            <template v-if="['self', 'phone'].includes(detail.source)">
              <el-button v-if="canConfirm(detail)" type="primary" @click="openStaffConfirm(detail)">确认完成</el-button>
              <el-button v-if="canReject(detail)" type="warning" plain @click="doReject(detail)">退回重修</el-button>
              <span v-else-if="!canConfirm(detail)" class="muted" style="font-size: 13px">
                等待具备{{ detail.source === 'phone' ? '电话' : '自主' }}报障确认权限的人员验收
              </span>
              <el-button v-if="canDispatch" type="danger" plain @click="closeVisible = true">关闭工单</el-button>
            </template>
            <template v-else>
              <div class="muted" style="font-size: 13px">
                ⏳ 已提交处理结果，等待报障人确认
              </div>
              <el-button v-if="canReject(detail)" type="warning" plain @click="doReject(detail)">退回重修</el-button>
              <el-button v-if="canDispatch" type="danger" plain @click="closeVisible = true">关闭工单</el-button>
            </template>
          </template>
        </div>
      </div>
      <el-skeleton v-else :rows="8" animated />
    </el-drawer>

    <!-- 受理 / 派单 -->
    <el-dialog v-model="assignVisible" :title="assignMode === 'accept' ? '受理工单' : '指派处理人'" width="420px" align-center>
      <el-form label-position="top">
        <el-form-item :label="assignMode === 'accept' ? '指派上门/处理人员（可不选，稍后再派）' : '处理人员'">
          <el-select v-model="assigneeId" placeholder="请选择" clearable style="width: 100%">
            <el-option v-for="u in engineers" :key="u.id" :label="`${u.name}（${u.role_text}）`" :value="u.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assignVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="doAssign">确定</el-button>
      </template>
    </el-dialog>

    <!-- 提交处理结果 -->
    <el-dialog v-model="finishVisible" title="提交处理结果" width="min(640px, 95vw)" align-center>
      <div v-if="detail" class="finish-summary">
        <span class="mono">{{ detail.code }}</span>
        <span class="sep">·</span>
        <b>{{ detail.device }}</b>
        <span class="sep">·</span>
        <span class="muted">原报类型：{{ detail.fault_type }}</span>
      </div>

      <el-form label-position="top" class="finish-form">
        <el-row :gutter="12">
          <el-col :xs="24" :sm="12">
            <el-form-item label="最终故障类型（可选择或手动输入）">
              <el-select
                v-model="finishForm.final_fault_type"
                filterable
                allow-create
                default-first-option
                clearable
                placeholder="选择或输入核实后的故障类型"
                style="width: 100%"
              >
                <el-option v-for="t in faultTypes" :key="t" :label="t" :value="t" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="12">
            <el-form-item label="故障原因">
              <el-input v-model="finishForm.fault_cause" placeholder="如：电源适配器损坏" maxlength="200" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-form-item label="处理说明" required>
          <el-input
            v-model="finishForm.solve_note"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="说明处理过程与结果，提交后等待验收"
          />
        </el-form-item>

        <el-form-item label="处理现场照片（选填，最多 6 张，单张 ≤ 10MB）">
          <div style="width: 100%">
            <div class="solve-photo-grid">
              <div v-for="(url, i) in finishForm.solve_photos" :key="url + i" class="solve-photo-item">
                <img :src="url" alt="处理现场照片" />
                <span class="solve-photo-del" @click="finishForm.solve_photos.splice(i, 1)">×</span>
              </div>
              <div v-if="finishForm.solve_photos.length < 6" class="solve-photo-add" @click="pickSolvePhotos">
                <span class="plus">＋</span>
                <span>{{ uploadingSolvePhoto ? '上传中' : '拍照/上传' }}</span>
              </div>
            </div>
            <input
              ref="solvePhotoInput"
              type="file"
              accept="image/*"
              multiple
              style="display: none"
              @change="onSolvePhotos"
            />
          </div>
        </el-form-item>

        <div class="mat-box">
          <div class="mat-box-head">
            <span class="mat-box-title">物资使用情况</span>
            <el-checkbox v-model="noMaterial">本次维修未使用物资</el-checkbox>
          </div>
          <div v-if="detail?.materials?.length" class="muted" style="font-size: 12px; margin-bottom: 8px">
            已登记领用物资会保留，如需补充请继续添加。
          </div>

          <template v-if="!noMaterial">
            <div
              v-for="(m, i) in finishForm.materials"
              :key="'in-' + i"
              class="mat-row mat-row-in"
            >
              <el-tag size="small" type="primary" effect="light" class="mat-tag">库内</el-tag>
              <el-select
                v-model="m.material_id"
                filterable
                placeholder="选择库内物资"
                class="mat-select"
                @change="onMaterialChange(m)"
              >
                <el-option
                  v-for="opt in materialOptions"
                  :key="opt.id"
                  :label="`${opt.name}${opt.spec ? ' · ' + opt.spec : ''}（库存 ${opt.stock}${opt.unit}）`"
                  :value="opt.id"
                />
              </el-select>
              <el-input-number
                v-model="m.qty"
                :min="materialIsUsage(m.material_id) ? 1 : 0.01"
                :precision="materialIsUsage(m.material_id) ? 0 : undefined"
                :step="1"
                controls-position="right"
                class="mat-qty"
              />
              <el-button :icon="Delete" circle size="small" class="mat-del" @click="finishForm.materials.splice(i, 1)" />
            </div>

            <div
              v-for="(ex, i) in finishForm.extra_materials"
              :key="'ex-' + i"
              class="mat-row mat-row-ex"
            >
              <el-tag size="small" type="warning" effect="light" class="mat-tag">库外</el-tag>
              <el-input v-model="ex.name" placeholder="物资名称（必填）" maxlength="80" class="ex-name" />
              <el-input v-model="ex.spec" placeholder="规格（选填）" maxlength="80" class="ex-spec" />
              <el-input-number v-model="ex.qty" :min="0.01" :step="1" controls-position="right" class="mat-qty" />
              <el-input v-model="ex.unit" placeholder="单位" maxlength="20" class="ex-unit" />
              <el-button :icon="Delete" circle size="small" class="mat-del" @click="finishForm.extra_materials.splice(i, 1)" />
            </div>

            <div class="mat-actions">
              <el-button :icon="Plus" size="small" @click="addMaterial">库内物资</el-button>
              <el-button :icon="Plus" size="small" @click="addExtraMaterial">库外临时物资</el-button>
              <span class="muted mat-hint">库内物资自动扣减库存，库外物资仅记录</span>
            </div>
          </template>
          <div v-else class="muted" style="font-size: 12px">
            本次不登记领用物资，无需扣减库存
          </div>
        </div>
      </el-form>

      <template #footer>
        <el-button @click="finishVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="submitting"
          :disabled="uploadingSolvePhoto"
          @click="doFinish"
        >提交</el-button>
      </template>
    </el-dialog>

    <!-- 确认工单完成 -->
    <el-dialog v-model="confirmVisible" title="确认工单完成" width="min(480px, 94vw)" align-center>
      <div v-if="confirmTarget" class="finish-summary" style="flex-direction: column; align-items: flex-start; gap: 3px">
        <div>
          <span class="mono">{{ confirmTarget.code }}</span>
          <span class="sep"> · </span>
          <b>{{ confirmTarget.device }}</b>
        </div>
        <div class="muted" style="font-size: 12.5px">📍 {{ confirmTarget.location }}</div>
        <div v-if="confirmTarget.solve_note" class="muted" style="font-size: 12.5px">🛠 {{ confirmTarget.solve_note }}</div>
      </div>
      <el-form label-position="top">
        <el-form-item label="验收评分">
          <el-rate
            v-model="confirmForm.rating"
            show-text
            :texts="['很不满意', '不满意', '一般', '满意', '非常满意']"
          />
        </el-form-item>
        <el-form-item label="确认说明（选填）">
          <el-input
            v-model="confirmForm.comment"
            type="textarea"
            :rows="2"
            maxlength="200"
            placeholder="补充验收情况或说明（选填）"
          />
        </el-form-item>
        <el-form-item label="手写签名（选填）">
          <div style="width: 100%">
            <sign-pad :key="confirmKey" ref="confirmSignRef" />
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="confirmVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="doStaffConfirm">确认完成</el-button>
      </template>
    </el-dialog>

    <!-- 关闭工单 -->
    <el-dialog v-model="closeVisible" title="关闭工单" width="420px" align-center>
      <el-input v-model="closeReason" type="textarea" :rows="3" placeholder="请填写关闭原因，如：重复报障、报障人撤销" maxlength="200" />
      <template #footer>
        <el-button @click="closeVisible = false">取消</el-button>
        <el-button type="danger" :loading="submitting" @click="doClose">确认关闭</el-button>
      </template>
    </el-dialog>

    <ticket-create-dialogs ref="createDialogs" @created="reload" />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Close, Delete, Download, EditPen, Phone, Plus, Refresh, Search } from '@element-plus/icons-vue'
import { api } from '../api'
import { auth } from '../store'
import { can, canDispatch as canDispatchRole, fmtTime, statusMeta } from '../utils'
import SignPad from '../components/SignPad.vue'
import TicketCreateDialogs from '../components/TicketCreateDialogs.vue'

const route = useRoute()
const createDialogs = ref(null)
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 15
const loading = ref(false)
const keyword = ref('')
const activeStatus = ref('all')
const onlyMine = ref(false)
const filterSource = ref('')
const filterAssignee = ref(null)
const filterFaultType = ref('')
const dateRange = ref(null)

const drawerVisible = ref(false)
const detail = ref(null)
const engineers = ref([])
const faultTypes = ref([])
const materialOptions = ref([])
function materialIsUsage(id) {
  return materialOptions.value.find((x) => x.id === id)?.measure_mode === 'usage'
}

const assignVisible = ref(false)
const assignMode = ref('assign')
const assigneeId = ref(null)

const finishVisible = ref(false)
const noMaterial = ref(false)
const solvePhotoInput = ref(null)
const uploadingSolvePhoto = ref(false)
const finishForm = reactive({
  final_fault_type: '',
  fault_cause: '',
  solve_note: '',
  solve_photos: [],
  materials: [],
  extra_materials: [],
})

const closeVisible = ref(false)
const closeReason = ref('')
const confirmVisible = ref(false)
const confirmTarget = ref(null)
const confirmForm = reactive({ rating: 5, comment: '' })
const confirmSignRef = ref(null)
const confirmKey = ref(0)
const submitting = ref(false)

const canDispatch = computed(() => canDispatchRole(auth.staff))
const canExport = computed(() => can(auth.staff, 'ticket.view') || canDispatchRole(auth.staff))
function canConfirm(ticket) {
  return ['self', 'phone'].includes(ticket.source) && can(auth.staff, `ticket.${ticket.source}_confirm`)
}
function canReject(ticket) {
  return canDispatch.value || canConfirm(ticket)
}
const canHandle = computed(() => {
  if (!detail.value || !auth.staff) return false
  if (can(auth.staff, 'ticket.dispatch')) return true
  return detail.value.assignee_id === auth.staff.id
})

onMounted(async () => {
  await Promise.all([loadList(), loadOptions()])
  if (route.query.open) openTicket({ id: Number(route.query.open) })
})

watch(() => route.fullPath, () => {
  const id = route.query.open
  if (id) openTicket({ id: Number(id) })
})

async function loadOptions() {
  try {
    const [users, mats, meta] = await Promise.all([
      api.users(),
      api.materialOptions(),
      api.meta(),
    ])
    engineers.value = users.items.filter((u) => u.active && u.role !== 'admin')
    materialOptions.value = mats.items
    faultTypes.value = meta.fault_types || []
  } catch (e) {
    /* ignore */
  }
}

function currentFilterParams() {
  return {
    status: activeStatus.value === 'all' ? '' : activeStatus.value,
    keyword: keyword.value,
    mine: onlyMine.value ? 1 : 0,
    source: filterSource.value || '',
    assignee_id: filterAssignee.value || '',
    fault_type: filterFaultType.value || '',
    date_from: dateRange.value?.[0] || '',
    date_to: dateRange.value?.[1] || '',
  }
}

async function loadList() {
  loading.value = true
  try {
    const res = await api.tickets({
      ...currentFilterParams(),
      page: page.value,
      page_size: pageSize,
    })
    items.value = res.items
    total.value = res.total
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function exportTickets() {
  const params = new URLSearchParams()
  Object.entries(currentFilterParams()).forEach(([k, v]) => {
    if (v !== '' && v !== null && v !== undefined) params.append(k, v)
  })
  window.location.assign('/api/staff/tickets/export.xlsx?' + params)
}

function reload() {
  page.value = 1
  loadList()
}

async function openTicket(row) {
  drawerVisible.value = true
  detail.value = null
  try {
    detail.value = await api.ticket(row.id)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function refreshDetail() {
  if (detail.value) return openTicket({ id: detail.value.id })
}

function openAssign(acceptOnly = false) {
  assignMode.value = 'assign'
  if (detail.value.status === 'pending') assignMode.value = 'accept'
  assigneeId.value = acceptOnly ? null : detail.value.assignee_id || null
  assignVisible.value = true
}

async function doAssign() {
  submitting.value = true
  try {
    if (detail.value.status === 'pending') {
      await api.acceptTicket(detail.value.id, assigneeId.value || undefined)
      ElMessage.success('已受理')
    } else {
      if (!assigneeId.value) {
        ElMessage.warning('请选择处理人员')
        submitting.value = false
        return
      }
      await api.assignTicket(detail.value.id, assigneeId.value)
      ElMessage.success('已改派')
    }
    assignVisible.value = false
    await Promise.all([refreshDetail(), loadList()])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function start() {
  try {
    await api.startTicket(detail.value.id)
    ElMessage.success('已开始处理')
    await Promise.all([refreshDetail(), loadList()])
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function openFinish() {
  if (!materialOptions.value.length || !faultTypes.value.length) loadOptions()
  finishForm.final_fault_type = detail.value.final_fault_type || detail.value.fault_type || ''
  finishForm.fault_cause = detail.value.fault_cause || ''
  finishForm.solve_note = detail.value.solve_note || ''
  finishForm.solve_photos = Array.isArray(detail.value.solve_photos) ? [...detail.value.solve_photos] : []
  finishForm.materials = []
  finishForm.extra_materials = []
  noMaterial.value = false
  finishVisible.value = true
}

function pickSolvePhotos() {
  if (uploadingSolvePhoto.value) return
  solvePhotoInput.value?.click()
}

async function onSolvePhotos(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  const remain = 6 - finishForm.solve_photos.length
  if (remain <= 0 || !files.length) return
  uploadingSolvePhoto.value = true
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
      finishForm.solve_photos.push(res.url)
    }
  } catch (e) {
    ElMessage.error(e.message || '图片上传失败')
  } finally {
    uploadingSolvePhoto.value = false
  }
}

function addMaterial() {
  finishForm.materials.push({ material_id: null, qty: 1, stock: null })
}

function addExtraMaterial() {
  finishForm.extra_materials.push({ name: '', spec: '', qty: 1, unit: '个' })
}

function onMaterialChange(m) {
  const opt = materialOptions.value.find((o) => o.id === m.material_id)
  m.stock = opt ? opt.stock : null
  if (opt) {
    m.unit = opt.unit
    if (opt.measure_mode === 'usage') {
      m.qty = Math.max(1, Math.round(m.qty || 1))
    }
  }
}

async function doFinish() {
  if (!finishForm.solve_note.trim()) {
    ElMessage.warning('请填写处理说明')
    return
  }
  const materials = noMaterial.value
    ? []
    : finishForm.materials
        .filter((m) => m.material_id)
        .map((m) => ({ material_id: m.material_id, qty: m.qty }))
  const extra_materials = noMaterial.value
    ? []
    : finishForm.extra_materials
        .map((ex) => ({
          name: (ex.name || '').trim(),
          spec: (ex.spec || '').trim(),
          unit: (ex.unit || '').trim() || '个',
          qty: Number(ex.qty || 0),
        }))
        .filter((ex) => ex.name)
  for (const ex of extra_materials) {
    if (!ex.qty || ex.qty <= 0) {
      ElMessage.warning(`库外物资「${ex.name}」数量必须大于 0`)
      return
    }
  }
  const totals = new Map()
  for (const m of materials) {
    if (!m.qty || m.qty <= 0) {
      ElMessage.warning('物资领用数量必须大于 0')
      return
    }
    totals.set(m.material_id, (totals.get(m.material_id) || 0) + Number(m.qty))
  }
  for (const [id, sumQty] of totals.entries()) {
    const opt = materialOptions.value.find((o) => o.id === id)
    if (opt && sumQty > opt.stock) {
      ElMessage.warning(`物资「${opt.name}」库存不足（现有 ${opt.stock}${opt.unit}）`)
      return
    }
  }
  submitting.value = true
  try {
    await api.finishTicket(detail.value.id, {
      final_fault_type: (finishForm.final_fault_type || '').trim(),
      fault_cause: finishForm.fault_cause,
      solve_note: finishForm.solve_note,
      solve_photos: finishForm.solve_photos,
      materials,
      extra_materials,
    })
    ElMessage.success('处理结果已提交，等待验收')
    finishVisible.value = false
    await Promise.all([refreshDetail(), loadList(), loadOptions()])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

function openStaffConfirm(target) {
  confirmTarget.value = target
  confirmForm.rating = 5
  confirmForm.comment = ''
  confirmKey.value += 1
  confirmVisible.value = true
}

async function doStaffConfirm() {
  if (!confirmTarget.value) return
  const signature = confirmSignRef.value?.toDataURL() || ''
  submitting.value = true
  try {
    await api.confirmStaffTicket(confirmTarget.value.id, {
      rating: confirmForm.rating,
      comment: confirmForm.comment,
      signature,
    })
    ElMessage.success('已确认完成并归档')
    confirmVisible.value = false
    const tasks = [loadList()]
    if (drawerVisible.value && detail.value?.id === confirmTarget.value.id) {
      tasks.push(refreshDetail())
    }
    await Promise.all(tasks)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function doReject(target) {
  let reason = ''
  try {
    const res = await ElMessageBox.prompt('请填写退回重修原因，工单将退回处理中并通知处理人', '退回重修', {
      confirmButtonText: '确认退回',
      cancelButtonText: '取消',
      inputPlaceholder: '如：故障现象复现，请继续排查',
      inputValidator: (v) => (v && v.trim() ? true : '请填写退回原因'),
    })
    reason = res.value.trim()
  } catch (e) {
    return
  }
  submitting.value = true
  try {
    await api.rejectTicket(target.id, reason)
    ElMessage.success('已退回处理中')
    await Promise.all([refreshDetail(), loadList()])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function doClose() {
  if (!closeReason.value.trim()) {
    ElMessage.warning('请填写关闭原因')
    return
  }
  submitting.value = true
  try {
    const res = await api.closeTicket(detail.value.id, closeReason.value)
    ElMessage.success(res.refunded?.length ? `工单已关闭，已退库：${res.refunded.join('、')}` : '工单已关闭')
    closeVisible.value = false
    closeReason.value = ''
    await Promise.all([refreshDetail(), loadList(), loadOptions()])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.ticket-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
}
.m-detail-close {
  display: none;
}
@media (max-width: 768px) {
  .m-detail-close {
    display: inline-flex;
    position: fixed;
    top: 10px;
    right: 10px;
    z-index: 3000;
    background: rgba(255, 255, 255, 0.94);
    border: 1px solid var(--line);
    box-shadow: 0 2px 8px rgba(31, 45, 61, 0.12);
  }
}
.sub-label {
  font-size: 12px;
  color: var(--ink-3);
  margin: 16px 0 6px;
}

.drawer-actions {
  margin-top: 22px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.asset-card {
  background: #f6f9ff;
  border: 1px solid #e1ebfa;
  border-radius: 10px;
  padding: 10px 12px;
}
.asset-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.video-list {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.ticket-video {
  width: min(260px, 100%);
  max-height: 180px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: #000;
}
.finish-summary {
  background: #f6f9ff;
  border: 1px solid #e1ebfa;
  border-radius: 8px;
  padding: 8px 12px;
  margin-bottom: 12px;
  font-size: 13px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.finish-summary .sep {
  color: #cbd5e1;
}
.finish-form :deep(.el-form-item) {
  margin-bottom: 12px;
}
.finish-form :deep(.el-form-item__label) {
  margin-bottom: 4px;
  line-height: 1.3;
  font-size: 12.5px;
}
.solve-photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.solve-photo-item {
  position: relative;
  width: 68px;
  height: 68px;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--line);
}
.solve-photo-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.solve-photo-del {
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
.solve-photo-add {
  width: 68px;
  height: 68px;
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
.solve-photo-add:hover {
  border-color: var(--brand);
  color: var(--brand);
}
.solve-photo-add .plus {
  font-size: 18px;
  line-height: 1;
}
.mat-box {
  background: #f8fafd;
  border: 1px solid #e5ebf5;
  border-radius: 10px;
  padding: 10px 12px;
}
.mat-box-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}
.mat-box-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-1);
}
.mat-row {
  display: grid;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.mat-row-in {
  grid-template-columns: auto 1fr 112px auto;
}
.mat-row-ex {
  grid-template-columns: auto 1.3fr 1fr 104px 66px auto;
}
.mat-tag {
  justify-self: start;
}
.mat-select,
.ex-name,
.ex-spec,
.ex-unit,
.mat-qty {
  width: 100%;
  min-width: 0;
}
.mat-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
}
.mat-hint {
  font-size: 12px;
}
@media (max-width: 640px) {
  .mat-row-in {
    grid-template-columns: auto 1fr auto;
    padding: 8px;
    background: #fff;
    border: 1px solid #e6ecf5;
    border-radius: 8px;
  }
  .mat-row-in .mat-select {
    grid-column: 1 / -1;
    order: 2;
  }
  .mat-row-in .mat-qty {
    order: 3;
    grid-column: 1 / 3;
  }
  .mat-row-in .mat-del {
    order: 1;
    grid-column: 3;
    justify-self: end;
  }
  .mat-row-ex {
    grid-template-columns: auto 1fr 72px auto;
    padding: 8px;
    background: #fff;
    border: 1px solid #f0e3cf;
    border-radius: 8px;
  }
  .mat-row-ex .mat-tag {
    grid-column: 1;
  }
  .mat-row-ex .mat-del {
    grid-column: 4;
    justify-self: end;
  }
  .mat-row-ex .ex-name {
    grid-column: 1 / -1;
  }
  .mat-row-ex .ex-spec {
    grid-column: 1 / -1;
  }
  .mat-row-ex .mat-qty {
    grid-column: 1 / 3;
  }
  .mat-row-ex .ex-unit {
    grid-column: 3 / 5;
  }
}
</style>
