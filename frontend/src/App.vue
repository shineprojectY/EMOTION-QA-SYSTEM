<script setup>
import { computed } from 'vue'
import { ChatDotRound, Setting, SwitchButton, User } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { userRef, decodeToken, clearToken, clearUser } from './api'

const route = useRoute()
const router = useRouter()
// 右上角展示信息以后端签发的 token 解码为准（权威），localStorage 仅作兜底；
// 依赖响应式 userRef，登录/登出后实时更新，无需刷新页面
const user = computed(() => {
  const u = userRef.value
  const tok = decodeToken()
  if (!u && !tok) return null
  return {
    user_id: tok?.user_id || u?.user_id,
    username: tok?.username || u?.username,
    role: tok?.role || u?.role,
  }
})

const handleSelect = (path) => {
  if (path !== route.path) router.push(path)
}

const handleLogout = () => {
  clearToken()
  clearUser()
  router.push('/login')
}
</script>

<template>
  <el-container class="app-container">
    <el-header class="app-header">
      <div class="logo">
        <el-icon :size="24" color="#409eff"><ChatDotRound /></el-icon>
        <span>大学生情绪与人际沟通问答系统</span>
      </div>

      <nav v-if="user" class="nav">
        <router-link
          to="/student"
          class="nav-link"
          :class="{ active: route.path === '/student' }"
        >
          <el-icon><User /></el-icon> 学生问答
        </router-link>
        <router-link
          v-if="user.role === 'admin'"
          to="/admin"
          class="nav-link"
          :class="{ active: route.path === '/admin' }"
        >
          <el-icon><Setting /></el-icon> 管理后台
        </router-link>
      </nav>

      <div v-if="user" class="user-info">
        <el-tag size="small" :type="user.role === 'admin' ? 'warning' : 'info'" effect="dark">
          {{ user.role === 'admin' ? '管理员' : '学生' }}
        </el-tag>
        <span class="username">{{ user.username }}</span>
        <el-button text size="small" @click="handleLogout">
          <el-icon><SwitchButton /></el-icon> 退出
        </el-button>
      </div>
    </el-header>

    <el-main class="app-main">
      <router-view />
    </el-main>
  </el-container>
</template>

<style scoped>
.app-container {
  height: 100vh;
  display: flex;
  flex-direction: column;
}

.app-header {
  display: flex;
  align-items: center;
  gap: 24px;
  background: #fff;
  border-bottom: 1px solid #ebeef5;
  padding: 0 24px;
  height: 60px;
  box-shadow: 0 1px 4px rgba(0, 21, 41, 0.06);
}

.logo {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 17px;
  font-weight: 600;
  color: #303133;
  white-space: nowrap;
}

.nav {
  display: flex;
  gap: 4px;
  flex: 1;
}

.nav-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  color: #606266;
  text-decoration: none;
  border-radius: 6px;
  font-size: 14px;
  transition: all 0.2s;
}

.nav-link:hover {
  color: #409eff;
  background: #ecf5ff;
}

.nav-link.active {
  color: #409eff;
  background: #ecf5ff;
  font-weight: 600;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
}

.username {
  color: #606266;
}

.app-main {
  flex: 1;
  padding: 0;
  background: #f5f7fa;
  overflow-y: auto;
}
</style>
