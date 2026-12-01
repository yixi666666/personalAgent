import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useThemeStore } from '../stores/theme'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      redirect: () => {
        const authStore = useAuthStore()
        return authStore.isAuthenticated ? '/chat' : '/login'
      },
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/LoginView.vue'),
      meta: { guestOnly: true },
    },
    {
      path: '/register',
      name: 'register',
      component: () => import('../views/RegisterView.vue'),
      meta: { guestOnly: true },
    },
    {
      path: '/chat',
      name: 'chat',
      component: () => import('../views/ChatView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/admin',
      name: 'admin',
      component: () => import('../views/AdminView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async to => {
  const authStore = useAuthStore()
  try {
    await authStore.initialize()
  } catch {
    authStore.clearCurrentUser()
  }

  if (to.meta.requiresAuth && !authStore.isAuthenticated) {
    return { name: 'login' }
  }
  // 登录后从 user_settings 同步主题偏好（每个用户登录会话只拉一次）
  if (authStore.isAuthenticated) {
    useThemeStore().syncFromServer(authStore.currentUser.id)
  }
  if (to.meta.requiresAdmin && !['admin', 'super_admin'].includes(authStore.currentUser?.role)) {
    return { name: 'chat' }
  }
  if (to.meta.guestOnly && authStore.isAuthenticated) {
    return { name: 'chat' }
  }
})

export default router
