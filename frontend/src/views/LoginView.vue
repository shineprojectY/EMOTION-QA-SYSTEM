<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ChatDotRound, Lock, Setting, User } from '@element-plus/icons-vue'
import { login, setToken, setUser } from '../api'

const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
const loading = ref(false)

const doLogin = async () => {
  if (!username.value || !password.value) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  loading.value = true
  try {
    const data = await login(username.value.trim(), password.value)
    setToken(data.token)
    setUser(data.user)
    ElMessage.success('登录成功')
    // 管理员登录后固定进管理后台，避免被未登录时访问 /student 产生的 redirect 参数带偏；
    // 学生登录则回到原先想访问的页面（但排除 /admin，路由守卫会拦截）
    const isAdminUser = data.user?.role === 'admin'
    const redirect = route.query.redirect
    const target = isAdminUser
      ? '/admin'
      : (redirect && redirect !== '/admin' ? redirect : '/student')
    router.replace(target)
  } catch (err) {
    ElMessage.error(err.message || '登录失败')
  } finally {
    loading.value = false
  }
}

const quickLogin = (role) => {
  if (role === 'admin') {
    username.value = 'admin'
    password.value = 'admin123'
  } else {
    username.value = 'student'
    password.value = '123456'
  }
  doLogin()
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <div class="login-header">
        <el-icon :size="40" color="#409eff"><ChatDotRound /></el-icon>
        <h1 class="login-title">大学生情绪与人际沟通问答系统</h1>
        <p class="login-subtitle">登录以使用学生问答或管理后台</p>
      </div>

      <el-form class="login-form" label-position="top" @submit.prevent="doLogin">
        <el-form-item label="用户名">
          <el-input
            v-model="username"
            size="large"
            placeholder="请输入用户名"
            :prefix-icon="User"
            @keyup.enter="doLogin"
          />
        </el-form-item>
        <el-form-item label="密码">
          <el-input
            v-model="password"
            size="large"
            type="password"
            placeholder="请输入密码"
            show-password
            :prefix-icon="Lock"
            @keyup.enter="doLogin"
          />
        </el-form-item>
        <el-button
          type="primary"
          size="large"
          class="submit-btn"
          :loading="loading"
          @click="doLogin"
        >
          登 录
        </el-button>
      </el-form>

      <div class="quick-login">
        <div class="quick-title">快速登录（测试账号）</div>
        <div class="quick-buttons">
          <el-button @click="quickLogin('student')">
            <el-icon><User /></el-icon> 学生 student/123456
          </el-button>
          <el-button type="warning" @click="quickLogin('admin')">
            <el-icon><Setting /></el-icon> 管理员 admin/admin123
          </el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  padding: 20px;
}

.login-card {
  width: 100%;
  max-width: 420px;
  background: #fff;
  border-radius: 16px;
  padding: 40px 36px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.2);
}

.login-header {
  text-align: center;
  margin-bottom: 32px;
}

.login-title {
  font-size: 20px;
  font-weight: 600;
  color: #303133;
  margin: 12px 0 6px;
}

.login-subtitle {
  font-size: 13px;
  color: #909399;
  margin: 0;
}

.login-form {
  margin-bottom: 24px;
}

.submit-btn {
  width: 100%;
  font-size: 15px;
  height: 44px;
}

.quick-login {
  border-top: 1px dashed #ebeef5;
  padding-top: 20px;
}

.quick-title {
  font-size: 12px;
  color: #909399;
  text-align: center;
  margin-bottom: 12px;
}

.quick-buttons {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
</style>
