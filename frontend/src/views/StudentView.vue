<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ChatDotRound, Document, Location, Clock, TrendCharts,
  Refresh, Search, Warning, InfoFilled, ZoomIn
} from '@element-plus/icons-vue'
import { addFavorite, askQuestion, deleteSession, downloadDocument, getDocuments, getFavorites, getFeedback, getHistory, removeFavorite, sendFeedback } from '../api'

// ========== 状态 ==========
const question = ref('')
const mode = ref('qa') // qa | hybrid | dense
const topK = ref(5)
const docId = ref('')
const docList = ref([])

const loading = ref(false)
const result = ref(null)   // ask 返回的 data
const errorMsg = ref('')
const sessionId = ref('')
const followUp = ref(false)
const rerank = ref(false)
const topic = ref('')
const fileType = ref('')
const topics = computed(() => [...new Set(docList.value.map(doc => doc.topic).filter(Boolean))])
const filteredDocs = computed(() => docList.value.filter(doc =>
  (!topic.value || topic.value === doc.topic) && (!fileType.value || fileType.value === doc.file_type)))
const showCollection = ref(false)
const favorites = ref([])
const myFeedback = ref([])

const openCollection = async () => {
  try {
    const [saved, feedback] = await Promise.all([getFavorites(), getFeedback()])
    favorites.value = saved
    myFeedback.value = feedback
    showCollection.value = true
  } catch (err) {
    ElMessage.error(err.message)
  }
}

const saveFavorite = async (body) => {
  try {
    await addFavorite(body)
    ElMessage.success('已收藏')
  } catch (err) {
    ElMessage.error(err.message)
  }
}

const discardFavorite = async (item) => {
  try {
    await removeFavorite(item.doc_id, item.chunk_id)
    favorites.value = await getFavorites()
  } catch (err) {
    ElMessage.error(err.message)
  }
}

const submitFeedback = async (body) => {
  let value
  try {
    const input = await ElMessageBox.prompt('请输入反馈内容', '提交纠错反馈', {
      inputType: 'textarea',
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      inputValidator: value => !!value?.trim() && value.length <= 1000 || '请输入 1–1000 个字符'
    })
    value = input.value
  } catch {
    return
  }
  try {
    await sendFeedback({ ...body, message: value })
    ElMessage.success('反馈已提交')
  } catch (err) {
    ElMessage.error(err.message)
  }
}


const historyVisible = ref(false)
const historyList = ref([])
// 证据详情放大
const detailVisible = ref(false)
const currentEvidence = ref(null)
const openDetail = (ev) => {
  currentEvidence.value = ev
  detailVisible.value = true
}

const saveSource = async (evidence) => {
  try {
    const blob = await downloadDocument(evidence.doc_id)
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = evidence.source
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 60000)
  } catch (err) {
    ElMessage.error(err.message || '原文下载失败')
  }
}

const openPdfPage = async (evidence) => {
  const tab = window.open('about:blank', '_blank')
  if (!tab) {
    ElMessage.warning('浏览器已拦截原文窗口，请允许弹窗或下载原文。')
    return
  }
  tab.opener = null
  try {
    const blob = await downloadDocument(evidence.doc_id)
    const url = URL.createObjectURL(blob)
    tab.location.href = `${url}#page=${evidence.page}`
    setTimeout(() => URL.revokeObjectURL(url), 60000)
  } catch (error) {
    tab.close()
    ElMessage.error(error.message || '原文页无法打开')
  }
}

// 推荐问题
const suggestedQuestions = [
  '和室友相处不来怎么办？',
  '考试压力大怎么调节？',
  '如何克服社交恐惧症？',
  '和同学发生矛盾怎么和解？',
  '情绪低落时该怎么办？'
]

// ========== 计算属性 ==========
const hasResult = computed(() => !!result.value)
const statusMap = {
  OK: { type: 'success', label: '检索成功', icon: InfoFilled },
  NO_HITS: { type: 'warning', label: '未找到相关资料', icon: Warning },
  INSUFFICIENT_EVIDENCE: { type: 'warning', label: '证据不足', icon: Warning },
  ANSWER_UNAVAILABLE: { type: 'danger', label: '回答暂不可用', icon: Warning }
}
const currentStatus = computed(() => statusMap[result.value?.status] || statusMap.OK)

const modeLabel = computed(() => ({
  qa: 'Qwen 带引用问答',
  hybrid: '混合检索（RRF 融合）',
  dense: '纯向量检索'
}[mode.value] || mode.value))

const timing = computed(() => result.value?.timing_ms || {})
const totalMs = computed(() => result.value?.waiting_ms ?? null)

// ========== 生命周期 ==========
onMounted(async () => {
  try {
    const data = await getDocuments()
    docList.value = data?.items || data || []
  } catch (e) {
    console.warn('加载文档列表失败:', e.message)
  }
})

// ========== 方法 ==========
const selectSuggested = (q) => {
  question.value = q
  doAsk()
}

const doAsk = async () => {
  const q = question.value.trim()
  if (!q) {
    ElMessage.warning('请输入您的问题')
    return
  }
  errorMsg.value = ''
  result.value = null
  loading.value = true
  const started = performance.now()

  try {
    const payload = {
      question: q,
      mode: mode.value,
      top_k: topK.value,
      follow_up: followUp.value,
      rerank: rerank.value,
      ...(topic.value ? { topic: topic.value } : {}),
      ...(fileType.value ? { file_type: fileType.value } : {}),
      ...(docId.value ? { doc_id: docId.value } : {}),
      ...(sessionId.value ? { session_id: sessionId.value } : {})
    }
    const data = await askQuestion(payload)
    result.value = { ...data, waiting_ms: Math.round(performance.now() - started) }
    if (data.session_id) sessionId.value = data.session_id
  } catch (err) {
    errorMsg.value = err.message || '请求失败'
    ElMessage.error(errorMsg.value)
  } finally {
    loading.value = false
  }
}

const resetAll = () => {
  question.value = ''
  result.value = null
  errorMsg.value = ''
  sessionId.value = ''
  followUp.value = false
  topic.value = ''
  fileType.value = ''
  docId.value = ''
}

const replay = (turn) => {
  result.value = turn
  question.value = turn.question
  mode.value = turn.mode
  sessionId.value = turn.session_id
  historyVisible.value = false
}

const clearHistory = async (turn) => {
  try {
    await ElMessageBox.confirm('删除此会话的全部问答和引用？', '清除会话', {
      confirmButtonText: '确定', cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteSession(turn.session_id)
    historyList.value = historyList.value.filter(item => item.session_id !== turn.session_id)
    if (sessionId.value === turn.session_id) resetAll()
  } catch (err) {
    ElMessage.error(err.message)
  }
}

const toggleHistory = async () => {
  historyVisible.value = !historyVisible.value
  if (historyVisible.value) {
    try {
      const data = await getHistory()
      historyList.value = data?.items || data || []
    } catch (e) {
      ElMessage.warning('加载历史失败')
    }
  }
}
</script>

<template>
  <div class="student-view">
    <!-- 搜索区 -->
    <div class="search-section">
      <div class="search-header">
        <h2 class="title">
          <el-icon :size="28" color="#409eff"><ChatDotRound /></el-icon>
          有什么情绪或人际沟通的问题？
        </h2>
        <p class="subtitle">输入问题，系统将从知识库中检索并提供可核对的证据出处</p>
      </div>

      <div class="search-bar">
        <el-input
          v-model="question"
          size="large"
          placeholder="例如：和室友相处不来怎么办？"
          clearable
          :disabled="loading"
          @keyup.enter="doAsk"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button
          type="primary"
          size="large"
          :loading="loading"
          @click="doAsk"
        >
          <el-icon class="btn-icon"><ChatDotRound /></el-icon>
          {{ mode === 'qa' ? '问答' : '检索' }}
        </el-button>
      </div>

      <div class="filter-row">
        <div class="filter-item">
          <span class="filter-label">模式：</span>
          <el-radio-group v-model="mode" size="default">
            <el-radio-button value="qa">🎯 Qwen 问答</el-radio-button>
            <el-radio-button value="hybrid">🔀 混合检索</el-radio-button>
            <el-radio-button value="dense">🧲 纯向量</el-radio-button>
          </el-radio-group>
        </div>
        <div class="filter-item">
          <span class="filter-label">返回：</span>
          <el-select v-model="topK" style="width: 90px">
            <el-option :value="3" label="3 条" />
            <el-option :value="5" label="5 条" />
            <el-option :value="10" label="10 条" />
          </el-select>
        </div>
        <div class="filter-item">
          <span class="filter-label">限定：</span>
          <el-select v-model="docId" placeholder="不限资料" clearable style="width: 220px">
            <el-option
              v-for="d in filteredDocs"
              :key="d.doc_id"
              :label="d.title + (d.status === 'READY' ? '' : ` [${d.status}]`)"
              :value="d.doc_id"
            />
          </el-select>
        </div>
        <el-select v-model="topic" aria-label="主题" placeholder="不限主题" clearable style="width: 125px" @change="docId = ''">
          <el-option v-for="item in topics" :key="item" :label="item" :value="item" />
        </el-select>
        <el-select v-model="fileType" aria-label="类型" placeholder="不限类型" clearable style="width: 125px" @change="docId = ''">
          <el-option v-for="item in ['pdf', 'txt', 'md']" :key="item" :label="item.toUpperCase()" :value="item" />
        </el-select>
        <el-checkbox v-model="rerank" :disabled="mode === 'dense'">精排去重</el-checkbox>
        <el-checkbox v-model="followUp" :disabled="!sessionId">结合上一问</el-checkbox>
        <el-button v-if="docId" text @click="saveFavorite({ doc_id: docId })">收藏资料</el-button>
        <el-button text @click="openCollection">收藏与反馈</el-button>
        <el-button text @click="resetAll">
          <el-icon><Refresh /></el-icon> 新会话
        </el-button>
        <el-button text @click="toggleHistory">
          <el-icon><Clock /></el-icon> 历史
        </el-button>
      </div>

      <!-- 推荐问题 -->
      <div v-if="!hasResult && !loading" class="suggested">
        <span class="suggested-label">试试：</span>
        <el-tag
          v-for="q in suggestedQuestions"
          :key="q"
          class="suggested-tag"
          effect="plain"
          @click="selectSuggested(q)"
        >{{ q }}</el-tag>
      </div>
    </div>

    <!-- 历史面板 -->
    <el-drawer v-model="historyVisible" title="历史问答" size="480px">
      <el-empty v-if="!historyList.length" description="暂无历史记录" />
      <div v-else>
        <div
          v-for="(h, idx) in historyList"
          :key="h.turn_id || idx"
          class="history-item"
        >
          <div class="h-question">
            <el-icon><ChatDotRound /></el-icon>
            {{ h.question }}
          </div>
          <div class="h-meta">
            <el-tag size="small" :type="h.status === 'OK' ? 'success' : 'warning'">
              {{ h.mode }} · {{ h.status }}
            </el-tag>
            <span class="h-time">{{ h.created_at || h.turn_id }}</span>
          </div>
          <div v-if="h.answer" class="h-answer">{{ h.answer }}</div>
          <el-button text @click="replay(h)">回看问答与证据</el-button>
          <el-button text type="danger" @click="clearHistory(h)">清除会话</el-button>
        </div>
      </div>
    </el-drawer>

    <el-drawer v-model="showCollection" title="收藏与反馈" size="min(520px, 100%)">
      <h3>我的收藏</h3>
      <el-empty v-if="!favorites.length" description="暂无收藏" />
      <div v-for="item in favorites" :key="`${item.doc_id}/${item.chunk_id}`" class="history-item">
        <strong>{{ item.title }}</strong>
        <span v-if="item.visibility !== 'current'"> · 历史版本</span>
        <p v-if="item.evidence">{{ item.evidence.excerpt }}</p>
        <el-button text @click="saveSource({ doc_id: item.doc_id, source: item.file_name })">下载原文</el-button>
        <el-button text @click="discardFavorite(item)">取消收藏</el-button>
      </div>
      <h3>我的反馈</h3>
      <el-empty v-if="!myFeedback.length" description="暂无反馈" />
      <p v-for="item in myFeedback" :key="item.feedback_id">
        {{ item.status === 'resolved' ? '已处理' : '待处理' }} · {{ item.message }}
      </p>
    </el-drawer>

    <!-- 错误提示 -->
    <div v-if="errorMsg" class="err-wrap">
      <el-alert :title="errorMsg" type="error" show-icon :closable="false" />
    </div>

    <!-- 结果区 -->
    <div v-if="hasResult" class="result-section">
      <!-- 状态条 -->
      <div class="result-header">
        <div class="header-left">
          <el-tag :type="currentStatus.type" effect="dark" size="large">
            <el-icon><component :is="currentStatus.icon" /></el-icon>
            {{ currentStatus.label }}
          </el-tag>
          <el-tag type="info" effect="plain">{{ modeLabel }}</el-tag>
          <span v-if="sessionId" class="session-tag">会话: {{ sessionId.slice(0, 12) }}...</span>
        </div>
        <div class="header-right">
          <span v-if="timing.retrieval_ms" class="time-chip">
            <el-icon><TrendCharts /></el-icon> 检索 {{ timing.retrieval_ms }}ms
          </span>
          <span v-if="timing.generation_ms" class="time-chip">
            <el-icon><ChatDotRound /></el-icon> 生成 {{ timing.generation_ms }}ms
          </span>
          <span v-if="totalMs !== null" class="time-chip total">
            <el-icon><Clock /></el-icon> 共 {{ totalMs }}ms
          </span>
        </div>
      </div>

      <!-- notice -->
      <el-alert
        v-if="result.notice"
        :title="result.notice"
        type="warning"
        show-icon
        :closable="false"
        class="notice-alert"
      />

      <!-- Qwen 回答区 -->
      <div v-if="result.answer" class="answer-card">
        <div class="answer-label">
          <el-icon><ChatDotRound /></el-icon> Qwen 回答
        </div>
        <div class="answer-text"><template v-for="(part, index) in result.answer.split(/(\[\d+\])/g)" :key="index"><sup v-if="index % 2" class="ref-ref">{{ part }}</sup><template v-else>{{ part }}</template></template></div>
      </div>

      <!-- 证据列表 -->
      <div class="evidences">
        <div class="evidences-header">
          <el-icon><Document /></el-icon>
          相关证据
          <el-tag size="small" type="info">{{ result.evidences?.length || 0 }} 条</el-tag>
        </div>

        <div v-if="!result.evidences?.length" class="no-evidence">
          <el-empty description="未找到可核对的证据片段" />
        </div>

        <el-card
          v-for="ev in result.evidences"
          :key="ev.chunk_id"
          class="ev-card ev-card-clickable"
          shadow="hover"
          @click="openDetail(ev)"
        >
          <div class="ev-rank-ref">
            <span class="ev-ref">{{ `[${ev.id}]` }}</span>
          </div>
          <div class="ev-body">
            <div class="ev-meta">
              <el-tag size="small" type="primary" effect="dark">
                <el-icon><Document /></el-icon> {{ ev.source }}
              </el-tag>
              <el-tag v-if="ev.page" size="small" effect="plain">
                <el-icon><Location /></el-icon> 第 {{ ev.page }} 页
              </el-tag>
              <span class="ev-score">
                {{ ev.score_type }}: {{ ev.score?.toFixed?.(4) || ev.score }}
              </span>
              <span v-if="ev.ranks" class="ev-ranks">
                (dense #{{ ev.ranks.dense }} · bm25 #{{ ev.ranks.bm25 }})
              </span>
            </div>
            <div class="ev-excerpt">{{ ev.excerpt }}</div>
            <div class="ev-foot">
              <span class="chunk-id">chunk_id: {{ ev.chunk_id }}</span>
              <span class="doc-id">doc_id: {{ ev.doc_id }}</span>
            </div>
            <div class="ev-tip"><el-icon><ZoomIn /></el-icon> 点击卡片放大查看详情</div>
          </div>
        </el-card>
      </div>
    </div>

    <!-- 证据详情放大弹窗 -->
    <el-dialog
      v-model="detailVisible"
      title="证据详情"
      width="640px"
      top="8vh"
    >
      <div v-if="currentEvidence" class="detail-wrap">
        <div class="detail-ref-big">{{ `[${currentEvidence.id}]` }}</div>
        <div class="detail-row">
          <span class="detail-label">资料来源</span>
          <span class="detail-source"><el-icon><Document /></el-icon> {{ currentEvidence.source }}</span>
        </div>
        <div class="detail-row">
          <span class="detail-label">页码</span>
          <span class="detail-page" v-if="currentEvidence.page"><el-icon><Location /></el-icon> 第 {{ currentEvidence.page }} 页</span>
          <span class="detail-page" v-else>—</span>
        </div>
        <div class="detail-row">
          <span class="detail-label">分数</span>
          <span class="detail-score">{{ currentEvidence.score_type }}: {{ currentEvidence.score?.toFixed?.(4) || currentEvidence.score }}</span>
        </div>
        <div class="detail-row">
          <span class="detail-label">检索名次</span>
          <span class="detail-ranks" v-if="currentEvidence.ranks">dense #{{ currentEvidence.ranks.dense }} · bm25 #{{ currentEvidence.ranks.bm25 }}</span>
          <span class="detail-ranks" v-else>—</span>
        </div>
        <div class="detail-row">
          <span class="detail-label">chunk_id</span>
          <code>{{ currentEvidence.chunk_id }}</code>
        </div>
        <div class="detail-row">
          <span class="detail-label">doc_id</span>
          <code>{{ currentEvidence.doc_id }}</code>
        </div>
        <el-button v-if="currentEvidence.page" @click="openPdfPage(currentEvidence)">打开原文第 {{ currentEvidence.page }} 页</el-button>
        <el-button @click="saveSource(currentEvidence)">下载原文</el-button>
        <el-button v-if="result?.turn_id" @click="saveFavorite({ turn_id: result.turn_id, evidence_no: currentEvidence.id })">收藏证据</el-button>
        <el-button v-if="result?.turn_id" @click="submitFeedback({ turn_id: result.turn_id, evidence_no: currentEvidence.id })">纠错反馈</el-button>
        <div class="detail-excerpt-label">证据正文摘录</div>
        <div class="detail-excerpt">{{ currentEvidence.excerpt }}</div>
      </div>
    </el-dialog>

    <!-- 空状态 -->
    <div v-if="!hasResult && !loading" class="empty-wrap">
      <el-empty description="输入问题开始问答或检索" />
    </div>
  </div>
</template>

<style scoped>
.student-view {
  max-width: 960px;
  margin: 0 auto;
  padding: 28px 20px;
}

/* 搜索区 */
.search-section {
  background: #fff;
  border-radius: 12px;
  padding: 28px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.04);
  margin-bottom: 20px;
}

.search-header {
  text-align: center;
  margin-bottom: 20px;
}

.title {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-size: 20px;
  font-weight: 600;
  color: #303133;
  margin: 0 0 6px;
}

.subtitle {
  color: #909399;
  font-size: 13px;
}

.search-bar {
  display: flex;
  gap: 10px;
  margin-bottom: 16px;
}

.search-bar .el-input { flex: 1; }
.btn-icon { margin-right: 4px; }

.filter-row {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  padding: 14px;
  background: #f5f7fa;
  border-radius: 8px;
}

.filter-item {
  display: flex;
  align-items: center;
  gap: 6px;
}

.filter-label {
  font-size: 12px;
  color: #606266;
  white-space: nowrap;
}

.suggested {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px dashed #ebeef5;
}

.suggested-label {
  font-size: 12px;
  color: #909399;
  margin-right: 6px;
}

.suggested-tag {
  margin: 3px;
  cursor: pointer;
}

.suggested-tag:hover {
  color: #409eff;
  border-color: #409eff;
}

/* 结果区 */
.result-section {
  background: #fff;
  border-radius: 12px;
  padding: 24px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.04);
}

.result-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  flex-wrap: wrap;
  gap: 10px;
}

.header-left, .header-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.session-tag {
  font-size: 12px;
  color: #909399;
}

.time-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: #606266;
  background: #f0f9ff;
  padding: 3px 10px;
  border-radius: 12px;
}

.time-chip.total {
  background: #ecf5ff;
  color: #409eff;
  font-weight: 600;
}

.notice-alert { margin-bottom: 16px; }

/* 回答卡片 */
.answer-card {
  background: linear-gradient(135deg, #e8f4fd, #f0f9eb);
  border: 1px solid #d4edda;
  border-radius: 10px;
  padding: 20px;
  margin-bottom: 20px;
}

.answer-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #67c23a;
  font-weight: 600;
  margin-bottom: 10px;
}

.answer-text {
  font-size: 15px;
  line-height: 1.9;
  color: #303133;
  white-space: pre-wrap;
}

.ref-ref {
  color: #409eff;
  font-weight: 600;
  cursor: pointer;
}

/* 证据列表 */
.evidences-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: #303133;
  margin-bottom: 12px;
}

.ev-card {
  margin-bottom: 14px;
  border-radius: 8px;
  transition: all 0.2s;
  overflow: visible;
}

.ev-card:hover {
  border-color: #409eff;
  transform: translateY(-2px);
}

.ev-card-clickable {
  cursor: pointer;
}

.ev-card-clickable:hover {
  box-shadow: 0 4px 16px rgba(64, 158, 255, 0.25);
}

.ev-tip {
  margin-top: 8px;
  font-size: 11px;
  color: #409eff;
  display: flex;
  align-items: center;
  gap: 3px;
  opacity: 0.85;
}

/* 证据详情放大弹窗 */
.detail-wrap {
  padding: 8px 4px;
}

.detail-ref-big {
  display: inline-block;
  background: #409eff;
  color: #fff;
  font-size: 18px;
  font-weight: 700;
  padding: 6px 14px;
  border-radius: 8px;
  margin-bottom: 18px;
}

.detail-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid #f0f2f5;
  font-size: 14px;
}

.detail-label {
  width: 90px;
  color: #909399;
  font-size: 13px;
  flex-shrink: 0;
}

.detail-source {
  font-size: 15px;
  font-weight: 600;
  color: #409eff;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.detail-page {
  font-size: 15px;
  font-weight: 600;
  color: #606266;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.detail-score {
  font-size: 16px;
  font-weight: 700;
  color: #e6a23c;
}

.detail-ranks {
  font-size: 14px;
  color: #606266;
  font-weight: 600;
}

.detail-row code {
  background: #f5f7fa;
  padding: 3px 8px;
  border-radius: 4px;
  font-size: 13px;
  color: #c7254e;
}

.detail-excerpt-label {
  margin-top: 16px;
  margin-bottom: 8px;
  font-size: 13px;
  color: #909399;
  font-weight: 600;
}

.detail-excerpt {
  background: #f5f7fa;
  border-left: 3px solid #409eff;
  padding: 14px 16px;
  border-radius: 6px;
  font-size: 15px;
  line-height: 1.8;
  color: #303133;
}

:deep(.el-card__body) {
  display: flex;
  gap: 14px;
  padding: 16px;
}

.ev-rank-ref {
  min-width: 36px;
}

.ev-ref {
  display: inline-block;
  background: #409eff;
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  padding: 4px 8px;
  border-radius: 6px;
}

.ev-body { flex: 1; }

.ev-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  flex-wrap: wrap;
}

.ev-score {
  margin-left: auto;
  font-size: 12px;
  font-weight: 600;
  color: #e6a23c;
}

.ev-ranks {
  font-size: 11px;
  color: #909399;
}

.ev-excerpt {
  font-size: 14px;
  line-height: 1.7;
  color: #303133;
  background: #fafafa;
  padding: 10px 12px;
  border-radius: 6px;
  border-left: 3px solid #409eff;
}

.ev-foot {
  margin-top: 8px;
  display: flex;
  gap: 16px;
  font-size: 11px;
  color: #909399;
  font-family: Consolas, monospace;
}

.err-wrap, .empty-wrap { padding: 16px 0; }

/* 历史 */
.history-item {
  padding: 12px;
  border-bottom: 1px solid #ebeef5;
}
.history-item:last-child { border-bottom: none; }

.h-question {
  font-size: 14px;
  font-weight: 600;
  color: #303133;
  display: flex;
  gap: 6px;
  margin-bottom: 6px;
}

.h-meta {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 6px;
}

.h-time {
  font-size: 11px;
  color: #909399;
}

.h-answer {
  font-size: 13px;
  color: #606266;
  line-height: 1.6;
  background: #fafafa;
  padding: 8px 10px;
  border-radius: 4px;
}

.no-evidence { padding: 20px 0; }
</style>
