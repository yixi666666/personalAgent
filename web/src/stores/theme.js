import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { getUserSettings, updateUserSettings } from '../api'

const STORAGE_KEY = 'app-theme-mode'
const MODES = ['auto', 'light', 'dark']

function getSystemDark() {
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

export const useThemeStore = defineStore('theme', () => {
  const mode = ref(localStorage.getItem(STORAGE_KEY) || 'auto')
  const systemDark = ref(getSystemDark())
  // 已从服务端同步过主题的用户 id，避免路由切换时重复拉取
  const syncedUserId = ref(null)

  const isDark = computed(() => (mode.value === 'auto' ? systemDark.value : mode.value === 'dark'))

  function apply() {
    document.documentElement.classList.toggle('dark', isDark.value)
  }

  // 监听系统主题变化，auto 模式下实时跟随
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
    systemDark.value = e.matches
    apply()
  })

  function _applyMode(value, { persistLocal = true, persistRemote = false } = {}) {
    mode.value = value
    if (persistLocal) localStorage.setItem(STORAGE_KEY, value)
    if (persistRemote) {
      // 未登录或网络异常时静默失败，本地主题仍然生效
      updateUserSettings({ theme: value }).catch(() => {})
    }
    apply()
  }

  async function syncFromServer(userId) {
    if (!userId || syncedUserId.value === userId) return
    syncedUserId.value = userId
    try {
      const settings = await getUserSettings()
      if (settings?.theme && MODES.includes(settings.theme)) {
        // 服务端已设置过主题：以服务端为准
        _applyMode(settings.theme)
      } else {
        // 服务端从未设置（存量用户为 NULL）：把本地偏好迁移上去
        _applyMode(mode.value, { persistLocal: false, persistRemote: true })
      }
    } catch {
      // 拉取失败时保留本地主题
    }
  }

  // 登出/登录态失效时调用，保证切换账号后能重新同步
  function resetSync() {
    syncedUserId.value = null
  }

  function setMode(value) {
    if (!MODES.includes(value)) return
    _applyMode(value, { persistRemote: true })
  }

  function cycle() {
    const idx = MODES.indexOf(mode.value)
    setMode(MODES[(idx + 1) % MODES.length])
  }

  // 初始化时立即应用，避免闪烁
  apply()

  return { mode, isDark, setMode, cycle, syncFromServer, resetSync }
})
