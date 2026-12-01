<template>
  <div class="sidebar">
    <div class="sidebar-header">
      <div class="sidebar-brand">
        <span class="sidebar-brand-name">小忆</span>
        <div class="sidebar-brand-actions">
          <button
            v-if="isAdminRole"
            class="header-icon-btn"
            type="button"
            title="管理控制台"
            aria-label="管理控制台"
            @click="emit('open-admin')"
          >
            <el-icon><Tools /></el-icon>
          </button>
          <button
            class="header-icon-btn"
            type="button"
            :title="`主题：${themeModeLabel}（点击切换）`"
            aria-label="主题"
            @click="cycleTheme"
          >
            <el-icon><Sunny v-if="themeStore.mode === 'light'" /><Moon v-else-if="themeStore.mode === 'dark'" /><Monitor v-else /></el-icon>
          </button>
          <button class="header-icon-btn inbox-btn" type="button" title="通知" aria-label="通知" @click="emit('open-inbox')">
            <el-icon><Bell /></el-icon>
            <span v-if="unreadCount > 0" class="inbox-badge">{{ unreadCount > 99 ? '99+' : unreadCount }}</span>
          </button>
          <button class="header-icon-btn" type="button" title="搜索会话" aria-label="搜索会话" @click="emit('open-search')">
            <el-icon><Search /></el-icon>
          </button>
        </div>
      </div>
      <el-button type="primary" class="new-chat-btn" @click="chatStore.newSession()">
        <el-icon><Plus /></el-icon>
        <span>新建会话</span>
      </el-button>
    </div>

    <div ref="listRef" class="session-list scrollable" @scroll="handleScroll">
      <div v-if="pinnedSessions.length" class="session-group-label">置顶</div>
      <div
        v-for="p in pinnedSessions"
        :key="p.id"
        class="session-item pinned"
        :class="{ active: p.id === chatStore.currentSessionId }"
        @click="chatStore.selectSession(p.id)"
      >
        <el-icon class="session-icon pinned-icon"><StarFilled /></el-icon>
        <div class="session-info">
          <div class="session-title">{{ p.title }}</div>
        </div>
        <el-dropdown
          class="session-menu"
          trigger="click"
          placement="bottom-end"
          @command="command => handlePinnedCommand(command, p.id)"
        >
          <el-button class="more-btn" text size="small" @click.stop>
            <el-icon><MoreFilled /></el-icon>
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="unpin">
                <el-icon><StarFilled /></el-icon>取消置顶
              </el-dropdown-item>
              <el-dropdown-item command="delete" divided style="color: var(--el-color-danger)">
                <el-icon><Delete /></el-icon>删除
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>

      <template v-for="group in sessionGroups" :key="group.key">
        <div v-if="group.items.length > 0" class="session-group-label">{{ group.label }}</div>
        <div
          v-for="s in group.items"
          :key="s.id"
          class="session-item"
          :class="{ active: s.id === chatStore.currentSessionId }"
          @click="chatStore.selectSession(s.id)"
        >
          <el-icon class="session-icon"><ChatDotRound /></el-icon>
          <div class="session-info">
            <div class="session-title">{{ s.title || '会话 ' + s.id.slice(0, 8) }}</div>
          </div>
          <el-dropdown
            class="session-menu"
            trigger="click"
            placement="bottom-end"
            @command="command => handleSessionCommand(command, s.id)"
          >
            <el-button class="more-btn" text size="small" @click.stop>
              <el-icon><MoreFilled /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="pin">
                  <el-icon><Star /></el-icon>置顶
                </el-dropdown-item>
                <el-dropdown-item command="delete" divided style="color: var(--el-color-danger)">
                  <el-icon><Delete /></el-icon>删除
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </template>
      <div v-if="chatStore.sessionsLoading" class="session-list-status">加载中...</div>
      <div
        v-else-if="chatStore.sessions.length > 0 && !chatStore.sessionsHasMore"
        class="session-list-status"
      >没有更多了</div>
      <el-empty v-if="chatStore.sessions.length === 0" description="暂无会话" :image-size="60" />
    </div>

    <button
      v-if="authStore.isGuest"
      class="upgrade-entry"
      type="button"
      @click="emit('open-upgrade')"
    >
      <el-icon><EditPen /></el-icon>
      <span>完善信息，保留账号</span>
    </button>

    <div
      class="sidebar-footer"
      role="button"
      tabindex="0"
      aria-label="打开设置"
      @click="emit('open-settings')"
      @keydown.enter="emit('open-settings')"
      @keydown.space.prevent="emit('open-settings')"
    >
      <div class="user-profile">
        <el-avatar :size="36" :src="authStore.currentUser?.avatar || ''" style="background: var(--el-color-primary)">
          {{ userInitial }}
        </el-avatar>
        <span class="user-nickname">{{ userName }}</span>
      </div>
      <el-icon class="settings-icon" aria-hidden="true"><Setting /></el-icon>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { Plus, Delete, ChatDotRound, MoreFilled, Star, StarFilled, Search, Bell, Setting, EditPen, Sunny, Moon, Monitor, Tools } from '@element-plus/icons-vue'
import { useChatStore } from '../stores/chat'
import { useAuthStore } from '../stores/auth'
import { useThemeStore } from '../stores/theme'

const emit = defineEmits(['open-inbox', 'open-search', 'open-settings', 'open-upgrade', 'open-admin'])
defineProps({
  unreadCount: { type: Number, default: 0 },
})
const chatStore = useChatStore()
const authStore = useAuthStore()
const userName = computed(() => authStore.currentUser?.display_name || authStore.currentUser?.username || '用户')
const userInitial = computed(() => Array.from(userName.value)[0] || '用')
// 仅 admin / super_admin 显示管理控制台入口按钮
const isAdminRole = computed(() => ['admin', 'super_admin'].includes(authStore.currentUser?.role))

const listRef = ref(null)
// 距底部多少像素时触发加载下一页
const LOAD_MORE_THRESHOLD = 60

// 主题模式三态循环：跟随系统 → 浅色 → 深色（持久化到 localStorage）
const themeStore = useThemeStore()
const themeModeLabels = { auto: '跟随系统', light: '浅色', dark: '深色' }
const themeModeLabel = computed(() => themeModeLabels[themeStore.mode])

function cycleTheme() {
  themeStore.cycle()
}

function handleScroll(event) {
  const el = event.target
  if (el.scrollTop + el.clientHeight >= el.scrollHeight - LOAD_MORE_THRESHOLD) {
    chatStore.loadMoreSessions()
  }
}

// 首屏内容不足以撑出滚动条时（大屏 + 会话较多），滚动事件永远不会触发，
// 这里主动续页直到出现滚动条或没有更多数据
async function fillViewport() {
  await nextTick()
  const el = listRef.value
  if (!el) return
  if (el.scrollHeight <= el.clientHeight + 1) chatStore.loadMoreSessions()
}

onMounted(fillViewport)
watch(() => chatStore.sessions.length, fillViewport)

// 置顶会话（后端 is_pinned 字段驱动，列表已按置顶优先排序）
const pinnedSessions = computed(() => chatStore.sessions.filter(s => s.is_pinned))

const DAY_MS = 24 * 60 * 60 * 1000

// display_time 格式为后端输出的 'YYYY-MM-DD HH:MM'（UTC+8，与浏览器本地时区一致）
function sessionTimeMs(session) {
  if (!session.display_time) return null
  const t = new Date(session.display_time.replace(' ', 'T')).getTime()
  return Number.isNaN(t) ? null : t
}

// 会话按时间分组：最近（7 天内）/ 30 天内 / 更早，空分组不渲染
const sessionGroups = computed(() => {
  const now = Date.now()
  const groups = [
    { key: 'recent', label: '最近', items: [] },
    { key: 'month', label: '30 天内', items: [] },
    { key: 'older', label: '更早', items: [] },
  ]
  for (const s of chatStore.sessions) {
    if (s.is_pinned) continue
    const t = sessionTimeMs(s)
    const age = t === null ? Infinity : now - t
    if (age <= 7 * DAY_MS) groups[0].items.push(s)
    else if (age <= 30 * DAY_MS) groups[1].items.push(s)
    else groups[2].items.push(s)
  }
  return groups
})

function handleSessionCommand(command, sessionId) {
  if (command === 'pin') chatStore.togglePin(sessionId, true)
  else if (command === 'delete') chatStore.removeSession(sessionId)
}

// 置顶条目菜单（取消置顶/删除）
function handlePinnedCommand(command, sessionId) {
  if (command === 'unpin') chatStore.togglePin(sessionId, false)
  else if (command === 'delete') chatStore.removeSession(sessionId)
}
</script>

<style scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  width: 100%;
  background: var(--el-fill-color-light);
  border-right: 1px solid var(--el-border-color-light);
  overflow: hidden !important;
}

.sidebar-header {
  padding: 12px 16px 16px;
  flex-shrink: 0;
}

.sidebar-brand {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 36px;
  margin-bottom: 10px;
}

.sidebar-brand-name {
  color: var(--el-text-color-primary);
  font-size: 18px;
  font-weight: 600;
}

.sidebar-brand-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}

.header-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--el-text-color-regular);
  font-size: 18px;
  cursor: pointer;
}

.header-icon-btn:hover {
  background: var(--el-fill-color-dark);
  color: var(--el-color-primary);
}

.header-icon-btn:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 1px;
}

.inbox-btn {
  position: relative;
}

.inbox-badge {
  position: absolute;
  top: -2px;
  right: -2px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 8px;
  background: var(--el-color-danger);
  color: var(--el-color-white);
  font-size: 10px;
  line-height: 16px;
  text-align: center;
  box-sizing: border-box;
}

.new-chat-btn {
  width: 100%;
}

.user-profile {
  display: flex;
  align-items: center;
  gap: 8px;
}

.user-nickname {
  font-size: 13px;
  font-weight: 500;
  color: var(--el-text-color-primary);
}

.session-list {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden !important;
  padding: 0 8px;
}

.session-list-status {
  padding: 10px 12px 14px;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  text-align: center;
}

.session-item {
  position: relative;
  display: flex;
  align-items: center;
  padding: 10px 12px;
  margin-bottom: 4px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.2s;
}

.session-item:hover {
  background: var(--el-fill-color-dark);
}

.session-item.active {
  background: var(--el-color-primary-light-8);
}

.session-icon {
  font-size: 18px;
  color: var(--el-color-primary);
  margin-right: 10px;
  flex-shrink: 0;
}

.session-info {
  flex: 1;
  min-width: 0;
}

.session-title {
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
}

.session-group-label {
  padding: 10px 12px 4px;
  font-size: 11px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  letter-spacing: 0.5px;
}

.session-group-label:first-child {
  padding-top: 4px;
}

.session-item.pinned {
  cursor: pointer;
}

.pinned-icon {
  color: var(--el-color-warning);
}

/* 三点菜单不占布局空间，悬停时浮在条目右侧内容之上 */
.session-menu {
  position: absolute;
  right: 6px;
  top: 50%;
  transform: translateY(-50%);
  line-height: 1;
  opacity: 0;
  transition: opacity 0.2s;
}

.session-item:hover .session-menu {
  opacity: 1;
}

.more-btn {
  color: var(--el-text-color-secondary);
}

/* 按钮背景与条目当前背景一致，避免文字从三点下透出 */
.session-item:hover .more-btn {
  background: var(--el-fill-color-dark);
}

.session-item.active:hover .more-btn {
  background: var(--el-color-primary-light-8);
}

.more-btn:hover {
  color: var(--el-color-primary);
}

.sidebar-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 16px;
  border-top: 1px solid var(--el-border-color-light);
  cursor: pointer;
}

/* 游客常驻入口：引导完善信息以保留账号 */
.upgrade-entry {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  width: calc(100% - 16px);
  margin: 6px 8px 0;
  padding: 8px 10px;
  border: 1px dashed var(--el-color-warning);
  border-radius: 8px;
  background: var(--el-color-warning-light-9);
  color: var(--el-color-warning-dark-2);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}

.upgrade-entry:hover {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
}

.settings-icon {
  flex-shrink: 0;
  color: var(--el-text-color-regular);
  font-size: 18px;
}

.sidebar-footer:hover,
.sidebar-footer:focus-visible {
  background: var(--el-fill-color-dark);
  outline: none;
}
</style>
