const jsonHeaders = { 'Content-Type': 'application/json' }

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function req(path, opts = {}) {
  const { method = 'GET', body, params } = opts
  let url = path
  if (params) {
    const q = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') q.append(k, v)
    })
    const s = q.toString()
    if (s) url += (url.includes('?') ? '&' : '?') + s
  }
  const res = await fetch(url, {
    method,
    credentials: 'include',
    headers: body !== undefined ? jsonHeaders : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    let msg = `请求失败（${res.status}）`
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') msg = data.detail
      else if (Array.isArray(data.detail)) msg = '提交内容不完整，请检查必填项'
      else if (data.detail) msg = '操作失败'
    } catch (e) {
      /* ignore */
    }
    throw new ApiError(msg, res.status)
  }
  const ct = res.headers.get('content-type') || ''
  return ct.includes('application/json') ? res.json() : res.text()
}

export const api = {
  // ---------- 报障人（免登录，Cookie 身份） ----------
  room: (qr) => req(`/api/public/room/${encodeURIComponent(qr)}`),
  meta: () => req('/api/public/meta'),
  createTicket: (data) => req('/api/public/tickets', { method: 'POST', body: data }),
  myTickets: () => req('/api/public/my-tickets'),
  publicTicket: (code, phone) => req(`/api/public/ticket/${encodeURIComponent(code)}`, { params: { phone } }),
  lookup: (phone) => req('/api/public/lookup', { params: { phone } }),
  confirmTicket: (code, data, phone) =>
    req(`/api/public/ticket/${encodeURIComponent(code)}/confirm`, { method: 'POST', body: data, params: { phone } }),
  rejectPublicTicket: (code, reason, phone) =>
    req(`/api/public/ticket/${encodeURIComponent(code)}/reject`, { method: 'POST', body: { reason }, params: { phone } }),
  cancelTicket: (code, phone) => req(`/api/public/ticket/${encodeURIComponent(code)}/cancel`, { method: 'POST', params: { phone } }),

  // ---------- 运维人员 ----------
  login: (username, password) => req('/api/staff/login', { method: 'POST', body: { username, password } }),
  loginOptions: () => req('/api/staff/login-options'),
  logout: () => req('/api/staff/logout', { method: 'POST' }),
  me: () => req('/api/staff/me'),
  changePassword: (old_password, new_password) =>
    req('/api/staff/me/password', { method: 'POST', body: { old_password, new_password } }),
  users: () => req('/api/staff/users'),
  createUser: (data) => req('/api/staff/users', { method: 'POST', body: data }),
  customRoles: () => req('/api/staff/custom-roles'),
  createCustomRole: (data) => req('/api/staff/custom-roles', { method: 'POST', body: data }),
  updateCustomRole: (id, data) => req(`/api/staff/custom-roles/${id}`, { method: 'PUT', body: data }),
  deleteCustomRole: (id) => req(`/api/staff/custom-roles/${id}`, { method: 'DELETE' }),
  updateBuiltinRole: (roleKey, data) => req(`/api/staff/builtin-roles/${encodeURIComponent(roleKey)}`, { method: 'PUT', body: data }),
  updateUser: (id, data) => req(`/api/staff/users/${id}`, { method: 'PUT', body: data }),
  deleteUser: (id) => req(`/api/staff/users/${id}`, { method: 'DELETE' }),
  settings: () => req('/api/staff/settings'),
  saveSettings: (data) => req('/api/staff/settings', { method: 'PUT', body: data }),
  emailSettings: () => req('/api/staff/settings/email'),
  saveEmailSettings: (data) => req('/api/staff/settings/email', { method: 'PUT', body: data }),
  testEmail: (to) => req('/api/staff/settings/email/test', { method: 'POST', body: { to } }),
  databaseSettings: () => req('/api/staff/settings/database'),
  testDatabase: (data) => req('/api/staff/settings/database/test', { method: 'POST', body: data }),
  saveDatabaseSettings: (data) => req('/api/staff/settings/database', { method: 'PUT', body: data }),

  // ---------- 工单 ----------
  notifications: (before) => req('/api/staff/tickets/notifications', { params: { before } }),
  tickets: (params) => req('/api/staff/tickets', { params }),
  ticket: (id) => req(`/api/staff/tickets/${id}`),
  acceptTicket: (id, assignee_id) => req(`/api/staff/tickets/${id}/accept`, { method: 'POST', body: { assignee_id } }),
  assignTicket: (id, assignee_id) => req(`/api/staff/tickets/${id}/assign`, { method: 'POST', body: { assignee_id } }),
  startTicket: (id) => req(`/api/staff/tickets/${id}/start`, { method: 'POST', body: {} }),
  finishTicket: (id, data) => req(`/api/staff/tickets/${id}/finish`, { method: 'POST', body: data }),
  confirmStaffTicket: (id, data) => req(`/api/staff/tickets/${id}/confirm`, { method: 'POST', body: data }),
  rejectTicket: (id, reason) => req(`/api/staff/tickets/${id}/reject`, { method: 'POST', body: { reason } }),
  closeTicket: (id, reason) => req(`/api/staff/tickets/${id}/close`, { method: 'POST', body: { reason } }),
  overview: () => req('/api/staff/tickets/stats/overview'),
  reportSummary: (period, anchor) => req('/api/staff/reports/summary', { params: { period, anchor } }),
  board: () => req('/api/staff/tickets/board'),
  dutyWeek: (week_start) => req('/api/staff/duty', { params: { week_start } }),
  saveDutyWeek: (data) => req('/api/staff/duty/week', { method: 'PUT', body: data }),
  addDutyAdjust: (data) => req('/api/staff/duty/adjustments', { method: 'POST', body: data }),
  deleteDutyAdjust: (id) => req(`/api/staff/duty/adjustments/${id}`, { method: 'DELETE' }),
  manualTicket: (data) => req('/api/staff/tickets/manual', { method: 'POST', body: data }),
  selfTicket: (data) => req('/api/staff/tickets/self', { method: 'POST', body: data }),
  async uploadTicketMedia(file) {
    const res = await fetch('/api/staff/tickets/upload', {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': file.type || 'application/octet-stream',
        'X-File-Name': encodeURIComponent(file.name || 'file'),
      },
      body: file,
    })
    if (!res.ok) {
      let msg = `上传失败（${res.status}）`
      try {
        const data = await res.json()
        if (typeof data.detail === 'string') msg = data.detail
      } catch (e) {
        /* ignore */
      }
      throw new ApiError(msg, res.status)
    }
    return res.json()
  },

  // ---------- 字典 / 分类 ----------
  dicts: (kind) => req(`/api/staff/dicts/${kind}`),
  createDict: (kind, data) => req(`/api/staff/dicts/${kind}`, { method: 'POST', body: data }),
  updateDict: (kind, id, data) => req(`/api/staff/dicts/${kind}/${id}`, { method: 'PUT', body: data }),
  deleteDict: (kind, id) => req(`/api/staff/dicts/${kind}/${id}`, { method: 'DELETE' }),
  categories: () => req('/api/staff/categories'),
  createCategory: (data) => req('/api/staff/categories', { method: 'POST', body: data }),
  updateCategory: (id, data) => req(`/api/staff/categories/${id}`, { method: 'PUT', body: data }),
  deleteCategory: (id) => req(`/api/staff/categories/${id}`, { method: 'DELETE' }),

  // ---------- 物资 ----------
  materials: (params) => req('/api/staff/materials', { params }),
  importMaterials: (content, filename) => req('/api/staff/materials/import', { method: 'POST', body: { content, filename } }),
  materialOptions: () => req('/api/staff/materials/options'),
  createMaterial: (data) => req('/api/staff/materials', { method: 'POST', body: data }),
  updateMaterial: (id, data) => req(`/api/staff/materials/${id}`, { method: 'PUT', body: data }),
  deleteMaterial: (id) => req(`/api/staff/materials/${id}`, { method: 'DELETE' }),
  inbound: (id, data) => req(`/api/staff/materials/${id}/inbound`, { method: 'POST', body: data }),
  outbound: (id, data) => req(`/api/staff/materials/${id}/outbound`, { method: 'POST', body: data }),
  adjustMaterial: (id, data) => req(`/api/staff/materials/${id}/adjust`, { method: 'POST', body: data }),
  stockLogs: (params) => req('/api/staff/stock-logs', { params }),

  // ---------- 设备台账 ----------
  assets: (params) => req('/api/staff/assets', { params }),
  assetMeta: () => req('/api/staff/assets/meta'),
  createAsset: (data) => req('/api/staff/assets', { method: 'POST', body: data }),
  updateAsset: (id, data) => req(`/api/staff/assets/${id}`, { method: 'PUT', body: data }),
  deleteAsset: (id) => req(`/api/staff/assets/${id}`, { method: 'DELETE' }),
  revealAssetPassword: (id) => req(`/api/staff/assets/${id}/reveal-password`, { method: 'POST', body: {} }),
  importAssets: (data) => req('/api/staff/assets/import', { method: 'POST', body: data }),

  // ---------- 房间 / 二维码 ----------
  rooms: (params) => req('/api/staff/rooms', { params }),
  createRoom: (data) => req('/api/staff/rooms', { method: 'POST', body: data }),
  updateRoom: (id, data) => req(`/api/staff/rooms/${id}`, { method: 'PUT', body: data }),
  deleteRoom: (id) => req(`/api/staff/rooms/${id}`, { method: 'DELETE' }),
  regenQr: (id) => req(`/api/staff/rooms/${id}/regen-qr`, { method: 'POST' }),
}
