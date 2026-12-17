import { createRouter, createWebHistory } from 'vue-router'
import { isLoggedIn, isAdmin } from '../api'

const routes = [
  { path: '/', redirect: () => (isAdmin() ? '/admin' : '/student') },
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/LoginView.vue'),
    meta: { title: '登录 · 大学生情绪与人际沟通问答系统', guest: true }
  },
  {
    path: '/student',
    name: 'Student',
    component: () => import('../views/StudentView.vue'),
    meta: { title: '学生问答' }
  },
  {
    path: '/admin',
    name: 'Admin',
    component: () => import('../views/AdminView.vue'),
    meta: { title: '管理后台', adminOnly: true }
  },
  { path: '/:pathMatch(.*)*', redirect: '/student' }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to) => {
  if (to.meta.guest) return true
  if (!isLoggedIn()) return { path: '/login', query: { redirect: to.fullPath } }
  if (to.meta.adminOnly && !isAdmin()) return { path: '/student' }
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title || '大学生情绪与人际沟通问答系统'
})

export default router
