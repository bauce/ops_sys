import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ensureAuth } from './store'
import { can } from './utils'

const routes = [
  { path: '/', component: () => import('./views/Home.vue') },
  { path: '/r/:qr', component: () => import('./views/Report.vue') },
  { path: '/mine', component: () => import('./views/Mine.vue') },
  { path: '/query', redirect: '/mine' },
  { path: '/login', component: () => import('./views/Login.vue') },
  {
    path: '/board',
    component: () => import('./views/Board.vue'),
    meta: { requiresStaff: true, anyPerm: ['ticket.dispatch', 'ticket.view'] },
  },
  {
    path: '/admin',
    component: () => import('./views/StaffLayout.vue'),
    meta: { requiresStaff: true },
    children: [
      { path: '', component: () => import('./views/Dashboard.vue') },
      {
        path: 'tickets',
        component: () => import('./views/Tickets.vue'),
        meta: { anyPerm: ['ticket.view', 'ticket.dispatch', 'ticket.handle'] },
      },
      {
        path: 'materials',
        component: () => import('./views/Materials.vue'),
        meta: { anyPerm: ['material.view', 'material.manage', 'material.approve'] },
      },
      {
        path: 'assets',
        component: () => import('./views/Assets.vue'),
        meta: { anyPerm: ['asset.view', 'asset.manage'] },
      },
      { path: 'rooms', component: () => import('./views/Rooms.vue') },
      {
        path: 'reports',
        component: () => import('./views/Reports.vue'),
        meta: { anyPerm: ['report.view'] },
      },
      {
        path: 'duty',
        component: () => import('./views/Duty.vue'),
        meta: { anyPerm: ['duty.manage', 'ticket.dispatch'] },
      },
      {
        path: 'settings',
        component: () => import('./views/Settings.vue'),
        meta: { anyPerm: ['user.manage', 'material.manage', 'material.approve'] },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  if (to.meta.requiresStaff || to.path.startsWith('/admin')) {
    const staff = await ensureAuth()
    if (!staff) {
      return { path: '/login', query: { redirect: to.fullPath } }
    }
    const anyPerm = to.matched.flatMap((m) => m.meta?.anyPerm || [])
    if (anyPerm.length && !anyPerm.some((p) => can(staff, p))) {
      ElMessage.warning('没有访问该页面的权限')
      return '/admin'
    }
  }
  return true
})

export default router
