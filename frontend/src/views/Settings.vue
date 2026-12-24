<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">系统设置</h2>
        <div class="page-sub">报障字典、物资分类、二维码地址与账号管理</div>
      </div>
    </div>

    <el-tabs v-model="activeTab" class="settings-tabs">
      <!-- 故障类型 / 常用设备 -->
      <el-tab-pane v-if="canUserManage" label="故障类型与设备" name="dicts">
        <div class="dicts-grid" style="align-items: start">
          <div class="section-card">
            <div class="card-title">
              <span>故障类型</span>
              <span class="muted" style="font-size: 12px">报障时供用户选择</span>
            </div>
            <div class="gap-8" style="margin-bottom: 12px">
              <el-input v-model="newFault" placeholder="新增故障类型" maxlength="30" @keyup.enter="addDict('fault_types')" />
              <el-button type="primary" @click="addDict('fault_types')">添加</el-button>
            </div>
            <el-table :data="faultTypes" size="small">
              <el-table-column prop="name" label="名称" />
              <el-table-column label="状态" width="80">
                <template #default="{ row }">
                  <el-switch :model-value="!!row.active" @change="(v) => toggleDict('fault_types', row, v)" />
                </template>
              </el-table-column>
              <el-table-column label="操作" width="70" align="right">
                <template #default="{ row }">
                  <el-button link type="danger" @click="removeDict('fault_types', row)">删除</el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>

          <div class="section-card">
            <div class="card-title">
              <span>常用设备</span>
              <div class="gap-8">
                <span class="muted" style="font-size: 12px">可配置对应故障类型与常见现象</span>
                <el-button type="primary" size="small" :icon="Plus" @click="openDeviceEdit()">新增设备</el-button>
              </div>
            </div>
            <div class="gap-8" style="margin-bottom: 12px">
              <el-input v-model="newDevice" placeholder="新增设备名称" maxlength="30" @keyup.enter="addDict('devices')" />
              <el-button type="primary" @click="addDict('devices')">添加</el-button>
            </div>
            <el-table :data="devices" size="small" max-height="460">
              <el-table-column prop="name" label="名称" width="110" />
              <el-table-column label="对应故障类型" min-width="150">
                <template #default="{ row }">
                  <template v-if="row.fault_types?.length">
                    <el-tag
                      v-for="ft in row.fault_types"
                      :key="ft"
                      size="small"
                      type="primary"
                      effect="light"
                      style="margin: 2px 4px 2px 0"
                    >{{ ft }}</el-tag>
                  </template>
                  <span v-else class="muted" style="font-size: 12px">全部通用</span>
                </template>
              </el-table-column>
              <el-table-column label="常见故障现象" min-width="170">
                <template #default="{ row }">
                  <template v-if="row.common_faults?.length">
                    <el-tag
                      v-for="f in row.common_faults.slice(0, 3)"
                      :key="f"
                      size="small"
                      effect="plain"
                      style="margin: 2px 4px 2px 0"
                    >{{ f }}</el-tag>
                    <span v-if="row.common_faults.length > 3" class="muted" style="font-size: 12px">
                      +{{ row.common_faults.length - 3 }}
                    </span>
                  </template>
                  <span v-else class="muted" style="font-size: 12px">未设置</span>
                </template>
              </el-table-column>
              <el-table-column label="状态" width="70">
                <template #default="{ row }">
                  <el-switch :model-value="!!row.active" @change="(v) => toggleDict('devices', row, v)" />
                </template>
              </el-table-column>
              <el-table-column label="操作" width="110" align="right">
                <template #default="{ row }">
                  <el-button link type="primary" @click="openDeviceEdit(row)">编辑</el-button>
                  <el-button link type="danger" @click="removeDict('devices', row)">删除</el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </div>
      </el-tab-pane>

      <!-- 物资分类 -->
      <el-tab-pane v-if="canMatManage" label="物资分类" name="categories">
        <div class="section-card">
          <div class="card-title">
            <span>物资分类与编号前缀</span>
            <el-button type="primary" size="small" :icon="Plus" @click="openCategory()">新增分类</el-button>
          </div>
          <p class="muted" style="font-size: 12.5px; margin-top: -6px">
            新增物资时按分类前缀自动生成编号，例如「线材」前缀为 XC，则编号为 XC-001、XC-002……
          </p>
          <el-table :data="categoryList" size="default">
            <el-table-column prop="name" label="分类名称" width="180" />
            <el-table-column label="编号前缀" width="140">
              <template #default="{ row }"><span class="mono">{{ row.prefix }}-001</span></template>
            </el-table-column>
            <el-table-column prop="material_count" label="物资数量" width="110" align="center" />
            <el-table-column label="操作" align="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openCategory(row)">编辑</el-button>
                <el-button link type="danger" :disabled="row.material_count > 0" @click="removeCategory(row)">删除</el-button>
              </template>
            </el-table-column>
            <template #empty><div class="empty-hint">暂无分类</div></template>
          </el-table>
        </div>
      </el-tab-pane>

      <el-tab-pane v-if="isAdmin" label="工单与 SLA" name="confirmation">
        <div class="section-card">
          <div class="card-title">扫码报障自动确认</div>
          <p class="muted">从运维人员提交处理结果时起计时。超时后系统自动结单，保留原处理说明，追加自动确认原因，不代填评分和签名。</p>
          <div class="gap-8" style="flex-wrap: wrap; margin: 18px 0">
            <label for="confirm-hours">等待时限</label>
            <el-input-number id="confirm-hours" v-model="confirmHours" :min="0" :max="8760" :precision="0" :disabled="!settingsReady" />
            <span>小时</span>
            <el-button type="primary" :loading="saving" :disabled="!settingsReady || confirmHours == null" @click="saveConfirmation">保存</el-button>
          </div>
          <p class="muted">默认 72 小时，设为 0 关闭。电话和自主报障仍需授权人员确认。</p>
          <el-alert v-if="confirmHours > 0" type="warning" :closable="false" show-icon
                    title="时限适用于已有待确认扫码工单。系统每分钟检查一次，已超时的工单将在下次检查时自动完成。" />
        </div>

        <div class="section-card" style="margin-top: 16px">
          <div class="card-title">SLA 超时预警阈值</div>
          <p class="muted" style="font-size: 13px; margin-top: -6px">
            用于报障实时大屏超时预警卡片以及运维报表「超时未受理」统计口径。
          </p>
          <el-form label-position="top" style="max-width: 680px; margin-top: 14px">
            <el-row :gutter="16">
              <el-col :xs="24" :sm="8">
                <el-form-item label="待受理超时（分钟）">
                  <el-input-number v-model="slaForm.sla_pending_minutes" :min="1" :max="1440" :precision="0" :disabled="!settingsReady" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="8">
                <el-form-item label="上门超时（分钟）">
                  <el-input-number v-model="slaForm.sla_accept_minutes" :min="1" :max="4320" :precision="0" :disabled="!settingsReady" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="8">
                <el-form-item label="处理超时（小时）">
                  <el-input-number v-model="slaForm.sla_processing_hours" :min="0.5" :max="720" :step="0.5" :disabled="!settingsReady" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>
            <el-button type="primary" :loading="saving" :disabled="!settingsReady" @click="saveSla">保存 SLA 配置</el-button>
          </el-form>
        </div>
      </el-tab-pane>

      <!-- 二维码地址 -->
      <el-tab-pane v-if="isAdmin" label="二维码地址" name="basic">
        <div class="section-card">
          <div class="card-title">二维码访问地址</div>
          <p class="muted" style="font-size: 13px; margin-top: -6px">
            手机扫码后打开的地址。留空则自动使用本机局域网 IP 生成。
            部署到内网服务器时填写手机可访问的固定地址，例如
            <code>http://192.168.1.50:8008</code>。修改后需重新打印二维码标签。
          </p>
          <div class="gap-8" style="max-width: 640px; margin-top: 12px">
            <el-input v-model="baseUrl" placeholder="如 http://192.168.1.50:8008" clearable />
            <el-button type="primary" :loading="saving" @click="saveBase">保存</el-button>
          </div>
        </div>
      </el-tab-pane>

      <!-- 数据库配置 -->
      <el-tab-pane v-if="isAdmin" label="数据库配置" name="database">
        <div class="section-card">
          <div class="card-title">
            <span>数据库连接配置</span>
            <div class="gap-8">
              <el-tag size="small" type="primary" effect="light">{{ dbEngineLabel(dbCurrent.engine) }}</el-tag>
              <el-tag size="small" type="info" effect="plain">
                {{ dbCurrent.source === 'file' ? '界面配置' : (dbCurrent.source === 'env' ? '环境变量' : '系统默认') }}
              </el-tag>
            </div>
          </div>
          <div class="muted" style="font-size: 13px; margin: -4px 0 12px">
            当前连接：<b>{{ dbCurrent.summary || 'SQLite（本地默认）' }}</b>
          </div>
          <el-alert
            type="warning"
            :closable="false"
            show-icon
            style="margin-bottom: 16px; border-radius: 8px"
            :title="dbCurrent.env_managed ? '数据库由部署环境变量管理。请在部署平台修改连接配置后重启应用。' : '切换数据库前请测试连接。新空库会自动建表并初始化账号，原库数据不会自动迁移。'"
          />
          <el-form v-if="!dbCurrent.env_managed" label-position="top" style="max-width: 720px">
            <el-form-item label="数据库类型">
              <el-radio-group v-model="dbForm.engine" @change="onDbEngineChange">
                <el-radio-button value="sqlite">SQLite（本地默认）</el-radio-button>
                <el-radio-button value="mysql">MySQL</el-radio-button>
                <el-radio-button value="mariadb">MariaDB</el-radio-button>
                <el-radio-button value="postgresql">PostgreSQL (PgSQL)</el-radio-button>
              </el-radio-group>
            </el-form-item>

            <el-alert
              v-if="dbForm.engine !== 'sqlite' && !dbDrivers[dbForm.engine]"
              type="error"
              :closable="false"
              show-icon
              style="margin-bottom: 14px; border-radius: 8px"
              :title="dbForm.engine === 'postgresql'
                ? '当前后端环境未安装 PostgreSQL 驱动，请先执行：pip install psycopg2-binary'
                : '当前后端环境未安装 MySQL/MariaDB 驱动，请先执行：pip install PyMySQL'"
            />

            <template v-if="dbForm.engine === 'sqlite'">
              <el-form-item label="SQLite 文件路径">
                <el-input v-model="dbForm.path" placeholder="留空使用默认路径 backend/data/ops.db" />
              </el-form-item>
            </template>

            <template v-else>
              <el-row :gutter="12">
                <el-col :span="16">
                  <el-form-item label="主机地址" required>
                    <el-input v-model="dbForm.host" placeholder="如 127.0.0.1 或 db.example.com" />
                  </el-form-item>
                </el-col>
                <el-col :span="8">
                  <el-form-item label="端口" required>
                    <el-input-number v-model="dbForm.port" :min="1" :max="65535" controls-position="right" style="width: 100%" />
                  </el-form-item>
                </el-col>
              </el-row>
              <el-row :gutter="12">
                <el-col :span="12">
                  <el-form-item label="数据库名" required>
                    <el-input v-model="dbForm.database" placeholder="如 ops_system" />
                  </el-form-item>
                </el-col>
                <el-col :span="12">
                  <el-form-item label="用户名" required>
                    <el-input v-model="dbForm.user" placeholder="数据库账号" />
                  </el-form-item>
                </el-col>
              </el-row>
              <el-row :gutter="12">
                <el-col :span="12">
                  <el-form-item label="密码">
                    <el-input
                      v-model="dbForm.password"
                      type="password"
                      show-password
                      :placeholder="dbCurrent.password_set && dbCurrent.engine === dbForm.engine ? '已设置，留空表示不修改' : '请输入数据库密码'"
                    />
                  </el-form-item>
                </el-col>
                <el-col v-if="dbForm.engine !== 'postgresql'" :span="12">
                  <el-form-item label="字符集">
                    <el-input v-model="dbForm.charset" placeholder="utf8mb4" />
                  </el-form-item>
                </el-col>
              </el-row>
              <el-form-item label="安全连接">
                <el-switch v-model="dbForm.ssl" active-text="启用 SSL / TLS 连接" />
              </el-form-item>
            </template>

            <div class="gap-8" style="flex-wrap: wrap">
              <el-button :loading="dbTesting" @click="testDb">测试连接</el-button>
              <el-button type="primary" :loading="dbSaving" @click="saveDb">保存并应用</el-button>
              <el-button v-if="dbCurrent.source === 'file'" :loading="dbSaving" @click="resetDb">恢复默认配置</el-button>
            </div>
            <div v-if="dbTestMsg" style="margin-top: 10px; font-size: 13px; color: #16a34a">
              {{ dbTestMsg }}
            </div>
          </el-form>
        </div>
      </el-tab-pane>

      <!-- 邮件配置 -->
      <el-tab-pane v-if="isAdmin" label="邮件通知" name="email">
        <div class="section-card">
          <div class="card-title">
            <span>SMTP 邮件配置</span>
            <el-switch v-model="mail.enabled" active-text="启用派单邮件提醒" />
          </div>
          <p class="muted" style="font-size: 13px; margin-top: -6px">
            配置后，受理员派单、管理员改派、改派时会自动给新处理人发送邮件提醒。
            常用邮箱服务：QQ 邮箱 smtp.qq.com:587（STARTTLS）或 465（SSL），企业邮箱请向信息中心确认参数。
          </p>
          <el-form label-position="top" style="max-width: 720px; margin-top: 12px">
            <el-row :gutter="12">
              <el-col :span="14">
                <el-form-item label="SMTP 服务器">
                  <el-input v-model="mail.smtp_host" placeholder="smtp.example.com" />
                </el-form-item>
              </el-col>
              <el-col :span="10">
                <el-form-item label="端口">
                  <el-input v-model="mail.smtp_port" placeholder="587" />
                </el-form-item>
              </el-col>
            </el-row>
            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="加密方式">
                  <el-select v-model="mail.smtp_secure" style="width: 100%">
                    <el-option label="STARTTLS（常用，587）" value="starttls" />
                    <el-option label="SSL（465）" value="ssl" />
                    <el-option label="不加密（内网 25）" value="none" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="SMTP 账号">
                  <el-input v-model="mail.smtp_user" placeholder="登录邮箱账号" />
                </el-form-item>
              </el-col>
            </el-row>
            <el-form-item label="SMTP 密码 / 授权码">
              <el-input
                v-model="mail.smtp_password"
                type="password"
                show-password
                :placeholder="mail.password_set ? '已设置，留空表示不修改' : '请输入邮箱授权码'"
              />
            </el-form-item>
            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="发件人邮箱">
                  <el-input v-model="mail.mail_from" placeholder="留空则使用 SMTP 账号" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="发件人名称">
                  <el-input v-model="mail.mail_from_name" placeholder="信息化运维系统" />
                </el-form-item>
              </el-col>
            </el-row>
            <div class="gap-8">
              <el-button type="primary" :loading="saving" @click="saveMail">保存配置</el-button>
              <el-input v-model="testTo" placeholder="接收测试邮件的邮箱" style="width: 260px" />
              <el-button :loading="testing" @click="sendTest">发送测试邮件</el-button>
            </div>
          </el-form>
        </div>
      </el-tab-pane>

      <!-- 账号 -->
      <el-tab-pane v-if="canUserManage" label="运维账号" name="accounts">
        <div class="section-card">
          <div class="card-title">
            <span>{{ isAdmin ? '运维账号' : '运维工程师' }}</span>
            <el-button type="primary" size="small" :icon="Plus" @click="openCreate">
              {{ isAdmin ? '新增账号' : '新增工程师' }}
            </el-button>
          </div>
          <el-table :data="users" v-loading="loading">
            <el-table-column prop="name" label="姓名" width="120" />
            <el-table-column prop="username" label="登录名" width="140">
              <template #default="{ row }"><span class="mono" style="font-size: 12.5px">{{ row.username }}</span></template>
            </el-table-column>
            <el-table-column label="角色" width="190">
              <template #default="{ row }">
                <el-tag
                  v-for="r in (row.roles || [row.role])"
                  :key="r"
                  size="small"
                  style="margin-right: 4px"
                  :type="r === 'admin' ? 'danger' : r === 'dispatcher' ? 'warning' : 'primary'"
                  effect="light"
                >
                  {{ roleName(r) }}
                </el-tag>
                <el-tag
                  v-for="r in (row.custom_roles || [])"
                  :key="'c' + r.id"
                  size="small"
                  style="margin-right: 4px"
                  type="success"
                  effect="light"
                >
                  {{ r.name }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="phone" label="电话" width="130" />
            <el-table-column prop="email" label="邮箱" min-width="180">
              <template #default="{ row }">
                <span :class="{ muted: !row.email }">{{ row.email || '未填写' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-switch
                  :model-value="!!row.active"
                  :disabled="row.username === 'admin'"
                  @change="(v) => toggleActive(row, v)"
                />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="210" align="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openEditUser(row)">编辑</el-button>
                <el-button link type="primary" @click="openReset(row)">重置密码</el-button>
                <el-button link type="danger" :disabled="!canDeleteUser(row)" @click="removeUser(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <div class="section-card">
          <div class="card-title">角色说明</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="系统管理员">全部权限：工单、电话代录、改派、物资、分类与字典、房间二维码、邮件配置、账号管理</el-descriptions-item>
            <el-descriptions-item label="报障受理员">受理派单、电话代录、改派与大屏、物资与分类、字典维护、运维工程师账号管理（权限可在「角色权限」中自定义调整）</el-descriptions-item>
            <el-descriptions-item label="运维工程师">查看指派给自己的工单、上门处理、登记领用物资（权限可在「角色权限」中自定义调整）</el-descriptions-item>
            <el-descriptions-item label="普通用户（报障人）">无需账号，扫房间二维码报障，凭手机号查询所有房间的报障与签字确认</el-descriptions-item>
          </el-descriptions>
        </div>
      </el-tab-pane>

      <el-tab-pane v-if="isAdmin" label="角色权限" name="roles">
        <div class="section-card">
          <div class="card-title">
            <span>内置角色</span>
            <span class="muted" style="font-size: 12px">系统管理员固定拥有全部权限；受理员、工程师可按需自定义</span>
          </div>
          <el-table :data="builtinRoles" v-loading="rolesLoading">
            <el-table-column label="角色名称" width="210">
              <template #default="{ row }">
                <span>{{ row.name }}</span>
                <el-tag size="small" type="info" effect="plain" style="margin-left: 6px">内置</el-tag>
                <el-tag v-if="row.is_customized" size="small" type="warning" effect="light" style="margin-left: 4px">已自定义</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="权限">
              <template #default="{ row }">
                <template v-if="row.permission_names?.length">
                  <el-tag
                    v-for="p in row.permission_names"
                    :key="p"
                    size="small"
                    effect="plain"
                    style="margin: 2px 4px 2px 0"
                  >{{ p }}</el-tag>
                </template>
                <span v-else class="muted" style="font-size: 12px">未分配任何权限</span>
              </template>
            </el-table-column>
            <el-table-column prop="user_count" label="账号数" width="90" align="center" />
            <el-table-column label="操作" width="170" align="right">
              <template #default="{ row }">
                <span v-if="!row.editable" class="muted" style="font-size: 12px">固定全权限</span>
                <template v-else>
                  <el-button link type="primary" @click="openBuiltinRole(row)">编辑权限</el-button>
                  <el-button v-if="row.is_customized" link type="warning" @click="resetBuiltinRole(row)">恢复默认</el-button>
                </template>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <div class="section-card">
          <div class="card-title">
            <span>自定义角色</span>
            <el-button type="primary" size="small" :icon="Plus" @click="openRole()">新增角色</el-button>
          </div>
          <el-alert
            type="info"
            :closable="false"
            show-icon
            style="margin-bottom: 12px; border-radius: 8px"
            title="自定义角色可自由勾选权限，并分配给账号；内置的受理员、工程师也可在上方直接调整权限。「运维组长」默认可以查看确认结果、确认自主报障和电话报障，三项权限可分别调整。"
          />
          <el-table :data="customRoles" v-loading="rolesLoading">
            <el-table-column prop="name" label="角色名称" width="150" />
            <el-table-column label="权限">
              <template #default="{ row }">
                <el-tag
                  v-for="p in row.permission_names"
                  :key="p"
                  size="small"
                  effect="plain"
                  style="margin: 2px 4px 2px 0"
                >{{ p }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="user_count" label="账号数" width="90" align="center" />
            <el-table-column label="操作" width="150" align="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openRole(row)">编辑</el-button>
                <el-button link type="danger" @click="removeRole(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-tab-pane>
    </el-tabs>

    <!-- 新增/编辑分类 -->
    <el-dialog v-model="categoryVisible" :title="categoryForm.id ? '编辑分类' : '新增分类'" width="400px" align-center>
      <el-form label-position="top">
        <el-form-item label="分类名称" required>
          <el-input v-model="categoryForm.name" placeholder="如 线材" />
        </el-form-item>
        <el-form-item label="编号前缀" required>
          <el-input v-model="categoryForm.prefix" placeholder="如 XC（1-4 位字母）" maxlength="4" />
        </el-form-item>
        <div class="muted" style="font-size: 12px">
          编号示例：{{ (categoryForm.prefix || 'XC').toUpperCase() }}-001
        </div>
      </el-form>
      <template #footer>
        <el-button @click="categoryVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveCategory">保存</el-button>
      </template>
    </el-dialog>

    <!-- 新增账号 -->
    <el-dialog v-model="createVisible" title="新增运维账号" width="440px" align-center>
      <el-form label-position="top">
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="姓名" required><el-input v-model="createForm.name" /></el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="登录名" required><el-input v-model="createForm.username" /></el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="角色（可多选，如同时是受理员与工程师）" required>
          <el-checkbox-group v-model="createForm.roles" :disabled="!isAdmin">
            <el-checkbox value="engineer">运维工程师</el-checkbox>
            <el-checkbox value="dispatcher">报障受理员</el-checkbox>
            <el-checkbox value="admin">系统管理员</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-form-item v-if="isAdmin" label="自定义角色（可多选）">
          <el-select v-model="createForm.role_ids" multiple clearable placeholder="不分配可留空" style="width: 100%">
            <el-option v-for="r in customRoles" :key="r.id" :label="r.name" :value="r.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="电话"><el-input v-model="createForm.phone" /></el-form-item>
        <el-form-item label="邮箱（用于接收派单提醒）">
          <el-input v-model="createForm.email" placeholder="name@company.com" />
        </el-form-item>
        <el-form-item label="初始密码" required><el-input v-model="createForm.password" placeholder="至少 6 位" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="doCreate">创建</el-button>
      </template>
    </el-dialog>

    <!-- 编辑账号 -->
    <el-dialog v-model="editUserVisible" title="编辑账号" width="440px" align-center>
      <el-form label-position="top">
        <el-form-item label="姓名"><el-input v-model="editUserForm.name" /></el-form-item>
        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="电话"><el-input v-model="editUserForm.phone" /></el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="角色">
              <el-checkbox-group v-model="editUserForm.roles" :disabled="!isAdmin">
                <el-checkbox value="engineer">运维工程师</el-checkbox>
                <el-checkbox value="dispatcher">受理员</el-checkbox>
                <el-checkbox value="admin">管理员</el-checkbox>
              </el-checkbox-group>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="邮箱（用于接收派单提醒）">
          <el-input v-model="editUserForm.email" placeholder="name@company.com" />
        </el-form-item>
        <el-form-item v-if="isAdmin" label="自定义角色（可多选）">
          <el-select v-model="editUserForm.role_ids" multiple clearable placeholder="不分配可留空" style="width: 100%">
            <el-option v-for="r in customRoles" :key="r.id" :label="r.name" :value="r.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <div style="display: flex; justify-content: space-between; align-items: center; width: 100%">
          <div>
            <el-button
              v-if="canDeleteUser(editUserForm)"
              type="danger"
              plain
              :loading="submitting"
              @click="removeUser(editUserForm)"
            >删除</el-button>
          </div>
          <div>
            <el-button @click="editUserVisible = false">取消</el-button>
            <el-button type="primary" :loading="submitting" @click="saveUser">保存</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <!-- 新增/编辑常用设备 -->
    <el-dialog v-model="deviceEditVisible" :title="deviceForm.id ? '编辑常用设备' : '新增常用设备'" width="540px" align-center>
      <el-form label-position="top">
        <el-form-item label="设备名称" required>
          <el-input v-model="deviceForm.name" maxlength="30" placeholder="如：激光打印机" />
        </el-form-item>
        <el-form-item label="对应故障类型（可多选）">
          <el-select
            v-model="deviceForm.fault_types"
            multiple
            clearable
            placeholder="留空则报障页展示全部故障类型"
            style="width: 100%"
          >
            <el-option v-for="f in activeFaultTypeOptions" :key="f.id" :label="f.name" :value="f.name" />
          </el-select>
          <div class="muted" style="font-size: 12px; margin-top: 4px">
            报障界面选中该设备后，故障类型仅展示这里配置的项，第一项为默认选中
          </div>
        </el-form-item>
        <el-form-item label="常见故障现象（每行一条）">
          <el-input
            v-model="deviceForm.common_faults_text"
            type="textarea"
            :rows="6"
            placeholder="例如：&#10;卡纸&#10;无法打印/脱机&#10;打印模糊/有黑线"
          />
          <div class="muted" style="font-size: 12px; margin-top: 4px">
            报障页选中该设备后，会展示这些现象供用户勾选（也可手动填写）
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="deviceEditVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveDeviceEdit">保存</el-button>
      </template>
    </el-dialog>

    <!-- 新增/编辑角色 -->
    <el-dialog v-model="roleVisible" :title="roleDialogTitle" width="620px" align-center>
      <el-form label-position="top">
        <el-form-item label="角色名称" required>
          <el-input v-model="roleForm.name" :disabled="!!roleForm.builtinKey" placeholder="如 运维组长" maxlength="20" />
        </el-form-item>
        <el-form-item label="权限">
          <div v-for="g in permissionGroups" :key="g.group" style="width: 100%; margin-bottom: 10px">
            <div style="font-size: 12px; color: var(--ink-3); margin-bottom: 4px">{{ g.group }}</div>
            <el-checkbox-group v-model="roleForm.permissions">
              <el-checkbox v-for="p in g.items" :key="p.key" :value="p.key">{{ p.name }}</el-checkbox>
            </el-checkbox-group>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="roleVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveRole">保存</el-button>
      </template>
    </el-dialog>

    <!-- 重置密码 -->
    <el-dialog v-model="resetVisible" title="重置密码" width="400px" align-center>
      <div class="muted" style="font-size: 13px; margin-bottom: 12px">{{ resetUser?.name }}（{{ resetUser?.username }}）</div>
      <el-input v-model="resetPassword" placeholder="输入新密码，至少 6 位" show-password />
      <template #footer>
        <el-button @click="resetVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="doReset">确定重置</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { api } from '../api'
import { auth } from '../store'
import { can, hasRole } from '../utils'

const isAdmin = computed(() => hasRole(auth.staff, 'admin'))
const canUserManage = computed(() => can(auth.staff, 'user.manage'))
const canMatManage = computed(() => can(auth.staff, 'material.manage') || can(auth.staff, 'material.approve'))
const activeTab = ref(canUserManage.value ? 'dicts' : (canMatManage.value ? 'categories' : 'dicts'))

const faultTypes = ref([])
const devices = ref([])
const newFault = ref('')
const newDevice = ref('')
const categoryList = ref([])
const categoryVisible = ref(false)
const categoryForm = reactive({ id: null, name: '', prefix: '' })

const baseUrl = ref('')
const confirmHours = ref()
const slaForm = reactive({
  sla_pending_minutes: 15,
  sla_accept_minutes: 60,
  sla_processing_hours: 4,
})
const settingsReady = ref(false)
const saving = ref(false)
const users = ref([])
const loading = ref(false)
const createVisible = ref(false)
const resetVisible = ref(false)
const editUserVisible = ref(false)
const editUserForm = reactive({ id: null, username: '', name: '', phone: '', email: '', roles: [], role_ids: [] })
const mail = reactive({
  smtp_host: '', smtp_port: '587', smtp_secure: 'starttls', smtp_user: '',
  smtp_password: '', mail_from: '', mail_from_name: '信息化运维系统',
  enabled: false, password_set: false,
})
const testTo = ref('')
const testing = ref(false)
const dbCurrent = reactive({ engine: 'sqlite', summary: '', source: 'default', password_set: false })
const dbDrivers = reactive({ sqlite: true, mysql: false, mariadb: false, postgresql: false })
const dbForm = reactive({
  engine: 'sqlite', path: '', host: '', port: 3306, user: '',
  password: '', database: '', ssl: false, charset: 'utf8mb4',
})
const dbTesting = ref(false)
const dbSaving = ref(false)
const dbTestMsg = ref('')
const resetUser = ref(null)
const resetPassword = ref('')
const submitting = ref(false)
const createForm = reactive({ name: '', username: '', roles: ['engineer'], role_ids: [], phone: '', email: '', password: '' })
const customRoles = ref([])
const builtinRoles = ref([])
const permissionGroups = ref([])
const rolesLoading = ref(false)
const roleVisible = ref(false)
const roleForm = reactive({ id: null, builtinKey: '', name: '', permissions: [] })
const roleDialogTitle = computed(() => {
  if (roleForm.builtinKey) return `编辑内置角色权限（${roleForm.name}）`
  return roleForm.id ? '编辑角色' : '新增角色'
})
const deviceEditVisible = ref(false)
const deviceForm = reactive({ id: null, name: '', fault_types: [], common_faults_text: '' })
const activeFaultTypeOptions = computed(() => faultTypes.value.filter((f) => f.active))

onMounted(async () => {
  const tasks = []
  if (canUserManage.value) {
    tasks.push(loadDicts(), loadUsers())
  }
  if (canMatManage.value) {
    tasks.push(loadCategories())
  }
  if (isAdmin.value) {
    tasks.push(loadSettings(), loadDatabase(), loadEmail(), loadRoles())
  }
  await Promise.all(tasks)
  if (canUserManage.value) activeTab.value = 'dicts'
  else if (canMatManage.value) activeTab.value = 'categories'
})

async function loadDicts() {
  try {
    const [f, d] = await Promise.all([api.dicts('fault_types'), api.dicts('devices')])
    faultTypes.value = f.items
    devices.value = d.items
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function addDict(kind) {
  const name = (kind === 'fault_types' ? newFault.value : newDevice.value).trim()
  if (!name) {
    ElMessage.warning('请输入名称')
    return
  }
  try {
    await api.createDict(kind, { name })
    if (kind === 'fault_types') newFault.value = ''
    else newDevice.value = ''
    await loadDicts()
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function toggleDict(kind, row, value) {
  try {
    await api.updateDict(kind, row.id, { active: value ? 1 : 0 })
    row.active = value ? 1 : 0
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function openDeviceEdit(row) {
  deviceForm.id = row?.id || null
  deviceForm.name = row?.name || ''
  deviceForm.fault_types = row?.fault_types?.length
    ? [...row.fault_types]
    : (row?.default_fault_type ? [row.default_fault_type] : [])
  deviceForm.common_faults_text = (row?.common_faults || []).join('\n')
  deviceEditVisible.value = true
}

async function saveDeviceEdit() {
  const name = (deviceForm.name || '').trim()
  if (!name) {
    ElMessage.warning('请填写设备名称')
    return
  }
  const common_faults = deviceForm.common_faults_text
    .split(/[\r\n]+/)
    .map((s) => s.trim())
    .filter(Boolean)
  const payload = {
    name,
    fault_types: deviceForm.fault_types,
    common_faults,
  }
  submitting.value = true
  try {
    if (deviceForm.id) {
      await api.updateDict('devices', deviceForm.id, payload)
    } else {
      await api.createDict('devices', payload)
    }
    ElMessage.success('已保存')
    deviceEditVisible.value = false
    await loadDicts()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function removeDict(kind, row) {
  try {
    await ElMessageBox.confirm(`确定删除「${row.name}」？`, '删除', { type: 'warning' })
  } catch (e) {
    return
  }
  try {
    await api.deleteDict(kind, row.id)
    await loadDicts()
    ElMessage.success('已删除')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function loadCategories() {
  try {
    const res = await api.categories()
    categoryList.value = res.items
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function openCategory(row) {
  categoryForm.id = row?.id || null
  categoryForm.name = row?.name || ''
  categoryForm.prefix = row?.prefix || ''
  categoryVisible.value = true
}

async function saveCategory() {
  if (!categoryForm.name.trim() || !categoryForm.prefix.trim()) {
    ElMessage.warning('请填写分类名称和编号前缀')
    return
  }
  submitting.value = true
  try {
    if (categoryForm.id) {
      await api.updateCategory(categoryForm.id, {
        name: categoryForm.name.trim(), prefix: categoryForm.prefix.trim(),
      })
    } else {
      await api.createCategory({
        name: categoryForm.name.trim(), prefix: categoryForm.prefix.trim(),
      })
    }
    ElMessage.success('保存成功')
    categoryVisible.value = false
    await loadCategories()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function removeCategory(row) {
  try {
    await ElMessageBox.confirm(`确定删除分类「${row.name}」？`, '删除分类', { type: 'warning' })
  } catch (e) {
    return
  }
  try {
    await api.deleteCategory(row.id)
    await loadCategories()
    ElMessage.success('已删除')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function loadSettings() {
  try {
    const s = await api.settings()
    baseUrl.value = s.public_base_url
    confirmHours.value = s.auto_confirm_hours
    slaForm.sla_pending_minutes = s.sla_pending_minutes ?? 15
    slaForm.sla_accept_minutes = s.sla_accept_minutes ?? 60
    slaForm.sla_processing_hours = s.sla_processing_hours ?? 4
    settingsReady.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function saveSla() {
  saving.value = true
  try {
    const res = await api.saveSettings({
      sla_pending_minutes: slaForm.sla_pending_minutes,
      sla_accept_minutes: slaForm.sla_accept_minutes,
      sla_processing_hours: slaForm.sla_processing_hours,
    })
    slaForm.sla_pending_minutes = res.sla_pending_minutes
    slaForm.sla_accept_minutes = res.sla_accept_minutes
    slaForm.sla_processing_hours = res.sla_processing_hours
    ElMessage.success('SLA 超时阈值已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

async function saveConfirmation() {
  saving.value = true
  try {
    const res = await api.saveSettings({ auto_confirm_hours: confirmHours.value })
    confirmHours.value = res.auto_confirm_hours
    ElMessage.success(confirmHours.value ? '自动确认时限已保存' : '已关闭自动确认')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

async function saveBase() {
  saving.value = true
  try {
    await api.saveSettings({ public_base_url: baseUrl.value.trim() })
    ElMessage.success('已保存，请重新打印二维码标签')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

async function loadUsers() {
  loading.value = true
  try {
    const res = await api.users()
    users.value = isAdmin.value
      ? res.items
      : res.items.filter(
          (u) => !(u.roles || [u.role]).some((r) => r !== 'engineer') && !(u.role_ids || []).length
        )
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function openCreate() {
  Object.assign(createForm, {
    name: '', username: '', roles: ['engineer'], role_ids: [], phone: '', email: '', password: '',
  })
  createVisible.value = true
}

async function doCreate() {
  if (!createForm.name || !createForm.username || !createForm.password) {
    ElMessage.warning('请填写姓名、登录名和初始密码')
    return
  }
  if (!createForm.roles.length) {
    ElMessage.warning('请至少选择一个角色')
    return
  }
  submitting.value = true
  try {
    await api.createUser({ ...createForm, role: createForm.roles[0] })
    ElMessage.success('账号已创建')
    createVisible.value = false
    await loadUsers()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

function openEditUser(row) {
  Object.assign(editUserForm, {
    id: row.id, username: row.username || '', name: row.name, phone: row.phone || '',
    email: row.email || '', roles: [...(row.roles || [row.role])],
    role_ids: [...(row.role_ids || [])],
  })
  editUserVisible.value = true
}

function canDeleteUser(row) {
  if (!row || !row.id) return false
  if (row.username === 'admin') return false
  if (row.id === auth.staff?.id) return false
  if (!isAdmin.value) {
    const roles = row.roles || (row.role ? [row.role] : [])
    if (roles.some((r) => r !== 'engineer')) return false
    if ((row.role_ids || []).length > 0) return false
  }
  return true
}

async function removeUser(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除账号「${row.name}（${row.username}）」？删除后无法恢复，历史工单中的办理人记录将保留。`,
      '删除账号',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' }
    )
  } catch (e) {
    return
  }
  submitting.value = true
  try {
    await api.deleteUser(row.id)
    ElMessage.success('账号已删除')
    editUserVisible.value = false
    await loadUsers()
    if (isAdmin.value) await loadRoles()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

function roleName(r) {
  return { admin: '系统管理员', dispatcher: '受理员', engineer: '工程师' }[r] || r
}

async function saveUser() {
  if (!editUserForm.name) {
    ElMessage.warning('请填写姓名')
    return
  }
  submitting.value = true
  try {
    const payload = {
      name: editUserForm.name,
      phone: editUserForm.phone,
      email: editUserForm.email,
    }
    if (isAdmin.value) {
      if (!editUserForm.roles.length) {
        ElMessage.warning('请至少选择一个角色')
        submitting.value = false
        return
      }
      payload.roles = editUserForm.roles
      payload.role_ids = editUserForm.role_ids
    }
    await api.updateUser(editUserForm.id, payload)
    ElMessage.success('已保存')
    editUserVisible.value = false
    await loadUsers()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function loadRoles() {
  rolesLoading.value = true
  try {
    const res = await api.customRoles()
    builtinRoles.value = res.builtin_roles || []
    customRoles.value = res.items || []
    permissionGroups.value = res.permissions?.groups || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    rolesLoading.value = false
  }
}

function openRole(row) {
  roleForm.id = row?.id || null
  roleForm.builtinKey = ''
  roleForm.name = row?.name || ''
  roleForm.permissions = [...(row?.permissions || [])]
  roleVisible.value = true
}

function openBuiltinRole(row) {
  roleForm.id = null
  roleForm.builtinKey = row.key
  roleForm.name = row.name
  roleForm.permissions = [...(row.permissions || [])]
  roleVisible.value = true
}

async function resetBuiltinRole(row) {
  try {
    await ElMessageBox.confirm(`确认将「${row.name}」权限恢复为系统默认？`, '恢复默认权限', { type: 'warning' })
    await api.updateBuiltinRole(row.key, { reset: true })
    ElMessage.success('已恢复默认权限')
    await loadRoles()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error(e.message || '操作失败')
  }
}

async function saveRole() {
  if (roleForm.builtinKey) {
    submitting.value = true
    try {
      await api.updateBuiltinRole(roleForm.builtinKey, { permissions: roleForm.permissions })
      ElMessage.success('已保存，成员刷新页面或重新登录后生效')
      roleVisible.value = false
      await loadRoles()
    } catch (e) {
      ElMessage.error(e.message)
    } finally {
      submitting.value = false
    }
    return
  }
  if (!roleForm.name.trim()) {
    ElMessage.warning('请填写角色名称')
    return
  }
  submitting.value = true
  try {
    const payload = { name: roleForm.name.trim(), permissions: roleForm.permissions }
    if (roleForm.id) await api.updateCustomRole(roleForm.id, payload)
    else await api.createCustomRole(payload)
    ElMessage.success('已保存')
    roleVisible.value = false
    await loadRoles()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function removeRole(row) {
  try {
    await ElMessageBox.confirm(`确认删除角色「${row.name}」？`, '删除角色', { type: 'warning' })
    await api.deleteCustomRole(row.id)
    ElMessage.success('已删除')
    await loadRoles()
  } catch (e) {
    if (e !== 'cancel') ElMessage.error(e.message || '删除失败')
  }
}

function dbEngineLabel(engine) {
  return { sqlite: 'SQLite', mysql: 'MySQL', mariadb: 'MariaDB', postgresql: 'PostgreSQL' }[engine] || engine
}

function onDbEngineChange(engine) {
  dbTestMsg.value = ''
  if (engine === 'postgresql') dbForm.port = 5432
  else if (engine === 'mysql' || engine === 'mariadb') dbForm.port = 3306
}

async function loadDatabase() {
  try {
    const res = await api.databaseSettings()
    const cfg = res.config || {}
    Object.assign(dbCurrent, cfg)
    Object.assign(dbDrivers, res.drivers || {})
    Object.assign(dbForm, {
      engine: cfg.engine || 'sqlite',
      path: cfg.path || '',
      host: cfg.host || '',
      port: cfg.port || (cfg.engine === 'postgresql' ? 5432 : 3306),
      user: cfg.user || '',
      password: '',
      database: cfg.database || '',
      ssl: !!cfg.ssl,
      charset: cfg.charset || 'utf8mb4',
    })
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function testDb() {
  dbTesting.value = true
  dbTestMsg.value = ''
  try {
    const res = await api.testDatabase({ ...dbForm })
    dbTestMsg.value = `连接成功：${dbEngineLabel(res.engine)}（${res.version}）`
    ElMessage.success('数据库连接测试成功')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    dbTesting.value = false
  }
}

async function saveDb() {
  try {
    await ElMessageBox.confirm(
      `确定保存并切换到「${dbEngineLabel(dbForm.engine)}」？系统会自动校验连接并在目标库初始化表结构。`,
      '切换数据库',
      { type: 'warning', confirmButtonText: '确认切换', cancelButtonText: '取消' }
    )
  } catch (e) {
    return
  }
  dbSaving.value = true
  dbTestMsg.value = ''
  try {
    const res = await api.saveDatabaseSettings({ ...dbForm })
    Object.assign(dbCurrent, res.config || {})
    dbForm.password = ''
    dbTestMsg.value = `已切换并初始化成功：${dbEngineLabel(res.config?.engine)}（${res.version}）`
    ElMessage.success('数据库配置已保存并应用')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    dbSaving.value = false
  }
}

async function resetDb() {
  try {
    await ElMessageBox.confirm('确定清除界面保存的数据库配置，恢复为环境变量或默认 SQLite？', '恢复默认配置', { type: 'warning' })
  } catch (e) {
    return
  }
  dbSaving.value = true
  dbTestMsg.value = ''
  try {
    await api.saveDatabaseSettings({ reset: true })
    await loadDatabase()
    ElMessage.success('已恢复默认数据库配置')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    dbSaving.value = false
  }
}

async function loadEmail() {
  try {
    const cfg = await api.emailSettings()
    Object.assign(mail, cfg, { enabled: !!cfg.mail_enabled, smtp_password: '' })
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function saveMail() {
  saving.value = true
  try {
    await api.saveEmailSettings({
      smtp_host: mail.smtp_host, smtp_port: mail.smtp_port,
      smtp_secure: mail.smtp_secure, smtp_user: mail.smtp_user,
      smtp_password: mail.smtp_password, mail_from: mail.mail_from,
      mail_from_name: mail.mail_from_name, mail_enabled: mail.enabled ? 1 : 0,
    })
    ElMessage.success('邮件配置已保存')
    await loadEmail()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

async function sendTest() {
  if (!testTo.value) {
    ElMessage.warning('请填写接收测试邮件的邮箱')
    return
  }
  testing.value = true
  try {
    await api.testEmail(testTo.value.trim())
    ElMessage.success('测试邮件已发送，请查收')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    testing.value = false
  }
}

function openReset(row) {
  resetUser.value = row
  resetPassword.value = ''
  resetVisible.value = true
}

async function doReset() {
  if (resetPassword.value.length < 6) {
    ElMessage.warning('密码至少 6 位')
    return
  }
  submitting.value = true
  try {
    await api.updateUser(resetUser.value.id, { password: resetPassword.value })
    ElMessage.success('密码已重置')
    resetVisible.value = false
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function toggleActive(row, value) {
  try {
    await api.updateUser(row.id, { active: value ? 1 : 0 })
    row.active = value ? 1 : 0
    ElMessage.success(value ? '已启用' : '已停用')
  } catch (e) {
    ElMessage.error(e.message)
  }
}
</script>

<style scoped>
.settings-tabs :deep(.el-tabs__header) {
  margin-bottom: 16px;
}
.dicts-grid {
  display: grid;
  grid-template-columns: 1fr 1.9fr;
  gap: 16px;
}
@media (max-width: 960px) {
  .dicts-grid {
    grid-template-columns: 1fr;
  }
}
</style>
