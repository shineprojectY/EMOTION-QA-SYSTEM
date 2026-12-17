<script setup>
import { ref, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox, ElTable, ElTableColumn, ElUpload } from 'element-plus'
import {
  Upload, Document, Setting, Refresh, Plus, FolderAdd, View,
  Warning, Loading, Check, CircleClose
} from '@element-plus/icons-vue'
import {
  changeDocument, getDocuments, getFeedback, resolveFeedback, uploadDocument, retryDocument
} from '../api'

// ========== 状态 ==========
const activeTab = ref('upload')
const fileList = ref([])       // 所有文档（含导入状态）
const pendingFiles = ref([])
const uploading = ref(false)
const uploadResult = ref(null)  // 最近一次上传结果
const loadingDocs = ref(false)

const batchTitle = ref('')
const versionOf = ref('')
const feedbackList = ref([])
const visibilityLabels = { current: '已发布', draft: '待发布', archived: '已下架' }

const fetchFeedback = async () => {
  try {
    feedbackList.value = await getFeedback()
  } catch (err) {
    ElMessage.error(err.message)
  }
}

watch(activeTab, tab => {
  if (tab === 'feedback') fetchFeedback()
})

const closeFeedback = async (item) => {
  try {
    await resolveFeedback(item.feedback_id)
    await fetchFeedback()
  } catch (err) {
    ElMessage.error(err.message)
  }
}

const updatePublication = async (row, action, topic) => {
  try {
    await changeDocument(row.doc_id, { action, topic })
    await fetchDocuments()
  } catch (err) {
    ElMessage.error(err.message)
  }
}

const editTopic = async (row) => {
  try {
    const { value } = await ElMessageBox.prompt('输入主题，留空可清除。', '编辑主题', {
      inputValue: row.topic,
      inputValidator: value => !value || value.length <= 80 || '主题最多 80 个字符'
    })
    await updatePublication(row, 'tag', value.trim())
  } catch {
    return
  }
}


// ========== 生命周期 ==========
onMounted(fetchDocuments)

// ========== 方法 ==========
async function fetchDocuments() {
  loadingDocs.value = true
  try {
    const data = await getDocuments()
    fileList.value = data?.items || data || []
  } catch (e) {
    ElMessage.error('加载文档列表失败：' + e.message)
  } finally {
    loadingDocs.value = false
  }
}

const doUpload = async (file) => {
  uploading.value = true
  uploadResult.value = null
  try {
    const data = await uploadDocument(file.raw || file, batchTitle.value || undefined, versionOf.value || undefined)
    uploadResult.value = data
    const status = data.status
    if (status === 'READY') {
      ElMessage.success(versionOf.value ? '版本入库成功，请在文档列表发布' : '上传并增量入库成功！')
      versionOf.value = ''
    } else if (status === 'FAILED') {
      ElMessage.error('上传但入库失败，请在列表中点击重试')
    } else {
      ElMessage.warning(`上传成功，当前状态: ${status}`)
    }
    await fetchDocuments()
  } catch (err) {
    ElMessage.error(err.message || '上传失败')
  } finally {
    uploading.value = false
  }
}

const doUploadBatch = async (files) => {
  if (!files?.length) return
  uploading.value = true
  let success = 0, fail = 0
  for (const f of [...files]) {
    try {
      uploadResult.value = await uploadDocument(f.raw, batchTitle.value || undefined)
      pendingFiles.value = pendingFiles.value.filter(item => item.uid !== f.uid)
      success++
    } catch { fail++ }
  }
  uploading.value = false
  if (success > 0) ElMessage.success(`完成：成功 ${success} 个${fail ? `，失败 ${fail} 个` : ''}`)
  else ElMessage.error(`全部失败`)
  await fetchDocuments()
}

const handleRetry = async (doc) => {
  try {
    await ElMessageBox.confirm(
      `确定重试「${doc.file_name}」的入库吗？`,
      '确认重试',
      { type: 'warning' }
    )
  } catch { return }

  try {
    await retryDocument(doc.doc_id)
    ElMessage.success('重试成功')
    await fetchDocuments()
  } catch (err) {
    ElMessage.error('重试失败：' + err.message)
  }
}

const statusMap = {
  READY: { type: 'success', label: '就绪', icon: Check },
  PROCESSING: { type: 'warning', label: '处理中', icon: Loading },
  FAILED: { type: 'danger', label: '失败', icon: CircleClose }
}

const formatSize = (bytes) => {
  if (!bytes) return '-'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}
</script>

<template>
  <div class="admin-view">
    <div class="page-header">
      <h2 class="page-title">
        <el-icon :size="24" color="#409eff"><Setting /></el-icon>
        知识库管理后台
      </h2>
      <p class="page-desc">上传资料到 corpus/ 并自动入库 Milvus，查看处理状态，重试失败任务</p>
    </div>

    <el-tabs v-model="activeTab" class="admin-tabs">
      <!-- ========== 上传资料 ========== -->
      <el-tab-pane label="上传资料" name="upload">
        <div class="upload-grid">
          <!-- 左：拖拽上传 -->
          <el-card shadow="never" class="upload-card">
            <template #header>
              <div class="card-header">
                <el-icon><FolderAdd /></el-icon>
                <span>选择文件上传</span>
              </div>
            </template>

            <div class="batch-title-row">
              <span class="batch-label">统一标题（可选）：</span>
              <el-input
                v-model="batchTitle"
                placeholder="留空则使用文件名"
                clearable
                style="flex: 1"
                size="small"
              />
            </div>

            <el-select v-model="versionOf" placeholder="独立资料（可选关联原版本）" clearable filterable>
              <el-option v-for="item in fileList.filter(doc => doc.status === 'READY')" :key="item.doc_id" :label="item.file_name" :value="item.doc_id" />
            </el-select>
            <!-- 单文件上传 -->
            <el-upload
              drag
              :auto-upload="false"
              :show-file-list="false"
              :on-change="(f) => doUpload(f.raw || f)"
              :disabled="uploading"
              accept=".pdf,.txt,.md"
            >
              <el-icon class="upload-icon"><Upload /></el-icon>
              <div class="el-upload__text">
                将文件拖到此处，或 <em>点击上传</em>
              </div>
              <template #tip>
                <div class="el-upload__tip">
                  支持 PDF、TXT、Markdown，单个文件不超过 50MB · 上传后自动入库
                </div>
              </template>
            </el-upload>

            <template v-if="!versionOf">
            <el-divider content-position="left">批量上传</el-divider>
            <el-upload
              :auto-upload="false"
              :show-file-list="true"
              v-model:file-list="pendingFiles"
              :disabled="uploading"
              multiple
              accept=".pdf,.txt,.md"
              style="width: 100%"
            >
              <el-button type="primary" :loading="uploading">
                <el-icon><Plus /></el-icon> 选择多个文件
              </el-button>
              <template #tip>
                <div class="el-upload__tip">
                  选好文件后点击下方「批量上传」按钮
                </div>
              </template>
            </el-upload>
            <el-button
              type="success"
              :loading="uploading"
              :disabled="!pendingFiles.length"
              style="margin-top: 12px; width: 100%"
              @click="doUploadBatch(pendingFiles)"
            >
              <el-icon><Upload /></el-icon> 批量上传并入库
            </el-button>

            </template>

            <!-- 最近上传结果 -->
            <div v-if="uploadResult" class="upload-result">
              <el-alert
                :type="uploadResult.status === 'READY' ? 'success' : uploadResult.status === 'FAILED' ? 'error' : 'warning'"
                :closable="false"
                show-icon
              >
                <template #title>
                  <strong>{{ uploadResult.file_name }}</strong>
                  · doc_id: <code>{{ uploadResult.doc_id }}</code>
                  · 状态: <el-tag size="small" :type="statusMap[uploadResult.status]?.type">
                    {{ statusMap[uploadResult.status]?.label || uploadResult.status }}
                  </el-tag>
                </template>
                <template v-if="uploadResult.page_count || uploadResult.chunk_count" #default>
                  {{ uploadResult.page_count ? `页数: ${uploadResult.page_count}` : '' }}
                  {{ uploadResult.page_count && uploadResult.chunk_count ? ' · ' : '' }}
                  {{ uploadResult.chunk_count ? `切块: ${uploadResult.chunk_count}` : '' }}
                </template>
                <template v-if="uploadResult.error_msg" #default>
                  <span class="error-msg">错误: {{ uploadResult.error_msg }}</span>
                </template>
              </el-alert>
            </div>
          </el-card>

          <!-- 右：知识库状态概览 -->
          <el-card shadow="never" class="status-card">
            <template #header>
              <div class="card-header">
                <el-icon><View /></el-icon>
                <span>导入状态概览</span>
                <el-button text size="small" @click="fetchDocuments">
                  <el-icon><Refresh /></el-icon> 刷新
                </el-button>
              </div>
            </template>

            <div v-if="loadingDocs" class="loading-wrap">
              <el-icon class="is-loading"><Loading /></el-icon> 加载中...
            </div>
            <div v-else class="stats">
              <div class="stat-item ready">
                <div class="stat-num">
                  {{ fileList.filter(d => d.status === 'READY').length }}
                </div>
                <div class="stat-label">就绪</div>
              </div>
              <div class="stat-item processing">
                <div class="stat-num">
                  {{ fileList.filter(d => d.status === 'PROCESSING').length }}
                </div>
                <div class="stat-label">处理中</div>
              </div>
              <div class="stat-item failed">
                <div class="stat-num">
                  {{ fileList.filter(d => d.status === 'FAILED').length }}
                </div>
                <div class="stat-label">失败</div>
              </div>
            </div>

            <div class="corpus-path">
              <div class="path-label">Corpus 目录：</div>
              <div class="path-value">corpus/（与后端启动目录一致）</div>
            </div>

            <div class="tip-box">
              <el-icon><Warning /></el-icon>
              <span>后端已开启 <code>BACKEND_MOCK_KB</code> 离线桩模式时，不连接 Docker Milvus，仅做流程演示</span>
            </div>
          </el-card>
        </div>
      </el-tab-pane>

      <!-- ========== 文档列表 ========== -->
      <el-tab-pane label="文档列表" name="list">
        <el-card shadow="never">
          <div class="list-header">
            <span class="list-title">全部导入文档</span>
            <el-button text :loading="loadingDocs" @click="fetchDocuments">
              <el-icon><Refresh /></el-icon> 刷新
            </el-button>
          </div>

          <el-table
            :data="fileList"
            style="width: 100%"
            stripe
            empty-text="尚无任何文档，请先上传"
            v-loading="loadingDocs"
          >
            <el-table-column prop="file_name" label="文件名" min-width="220">
              <template #default="{ row }">
                <div class="filename-cell">
                  <el-icon><Document /></el-icon>
                  <span>{{ row.file_name }}</span>
                </div>
              </template>
            </el-table-column>

            <el-table-column prop="file_type" label="类型" width="90">
              <template #default="{ row }">
                <el-tag size="small" type="info">{{ row.file_type?.toUpperCase() }}</el-tag>
              </template>
            </el-table-column>

            <el-table-column prop="title" label="标题" min-width="180">
              <template #default="{ row }">{{ row.title || '-' }}</template>
            </el-table-column>

            <el-table-column label="规模" width="140">
              <template #default="{ row }">
                <span v-if="row.page_count" class="scale">📄 {{ row.page_count }} 页</span>
                <span v-if="row.chunk_count" class="scale">🧩 {{ row.chunk_count }} 块</span>
                <span v-if="!row.page_count && !row.chunk_count" class="scale">-</span>
              </template>
            </el-table-column>

            <el-table-column prop="status" label="状态" width="110">
              <template #default="{ row }">
                <el-tag :type="statusMap[row.status]?.type" effect="dark">
                  <el-icon class="tag-icon">
                    <component :is="statusMap[row.status]?.icon" v-if="statusMap[row.status]?.icon !== Loading || row.status !== 'READY'">
                      {{ row.status === 'READY' ? '✓' : row.status === 'PROCESSING' ? '⏳' : '✗' }}
                    </component>
                  </el-icon>
                  {{ statusMap[row.status]?.label || row.status }}
                </el-tag>
              </template>
            </el-table-column>

            <el-table-column prop="doc_id" label="doc_id" min-width="220">
              <template #default="{ row }">
                <code class="doc-id">{{ row.doc_id }}</code>
              </template>
            </el-table-column>

            <el-table-column prop="created_at" label="上传时间" width="160">
              <template #default="{ row }">{{ row.created_at || '-' }}</template>
            </el-table-column>

            <el-table-column label="主题" prop="topic" width="135" />
            <el-table-column label="发布状态" width="110">
              <template #default="{ row }">{{ visibilityLabels[row.visibility] }}</template>
            </el-table-column>
            <el-table-column label="操作" width="220" fixed="right">
              <template #default="{ row }">
                <el-button
                  v-if="row.status === 'FAILED'"
                  type="warning"
                  size="small"
                  @click="handleRetry(row)"
                >
                  <el-icon><Refresh /></el-icon> 重试
                </el-button>
                <el-button v-if="row.status === 'READY' && row.visibility !== 'current'" size="small" text @click="updatePublication(row, 'publish')">发布</el-button>
                <el-button v-if="row.status === 'READY' && row.visibility === 'current'" size="small" text @click="updatePublication(row, 'archive')">下架</el-button>
                <el-button size="small" text @click="editTopic(row)">主题</el-button>
              </template>
            </el-table-column>
          </el-table>

          <!-- 错误信息展开 -->
          <div v-for="d in fileList.filter(x => x.status === 'FAILED' && x.error_msg)" :key="d.doc_id" class="error-detail">
            <el-alert
              :title="`${d.file_name} - ${d.error_msg}`"
              type="error"
              show-icon
              :closable="false"
            />
          </div>
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="读者反馈" name="feedback">
        <el-table :data="feedbackList" empty-text="暂无反馈">
          <el-table-column prop="doc_id" label="资料编号" width="180" />
          <el-table-column prop="message" label="反馈内容" />
          <el-table-column label="状态" width="120">
            <template #default="{ row }">
              <el-button v-if="row.status === 'open'" text @click="closeFeedback(row)">标为已处理</el-button>
              <span v-else>已处理</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.admin-view {
  max-width: 1200px;
  margin: 0 auto;
  padding: 24px 20px;
}

.page-header {
  margin-bottom: 20px;
}

.page-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 20px;
  font-weight: 600;
  color: #303133;
  margin: 0 0 6px;
}

.page-desc {
  color: #909399;
  font-size: 13px;
  margin: 0;
}

.admin-tabs {
  background: #fff;
  border-radius: 12px;
  padding: 8px 20px 20px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.04);
}

.card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  color: #303133;
}

.upload-grid {
  display: grid;
  grid-template-columns: 1.3fr 1fr;
  gap: 20px;
}

.upload-card, .status-card {
  border-radius: 8px;
}

.batch-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 16px;
}

.batch-label {
  font-size: 12px;
  color: #606266;
  white-space: nowrap;
}

.upload-icon {
  font-size: 48px;
  color: #c0c4cc;
  margin-bottom: 12px;
}

.upload-result {
  margin-top: 16px;
}

.error-msg {
  color: #f56c6c;
  font-size: 12px;
}

code {
  font-family: Consolas, monospace;
  background: #f5f7fa;
  padding: 2px 6px;
  border-radius: 3px;
  font-size: 12px;
}

/* 状态卡片 */
.loading-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: #909399;
  padding: 40px 0;
}

.stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin-bottom: 20px;
}

.stat-item {
  text-align: center;
  padding: 16px 8px;
  border-radius: 10px;
  color: #fff;
}

.stat-item.ready { background: linear-gradient(135deg, #67c23a, #85ce61); }
.stat-item.processing { background: linear-gradient(135deg, #e6a23c, #ebb563); }
.stat-item.failed { background: linear-gradient(135deg, #f56c6c, #f78989); }

.stat-num {
  font-size: 28px;
  font-weight: 700;
}

.stat-label {
  font-size: 12px;
  opacity: 0.9;
}

.corpus-path {
  padding: 12px;
  background: #f5f7fa;
  border-radius: 6px;
  margin-bottom: 12px;
}

.path-label {
  font-size: 11px;
  color: #909399;
}

.path-value {
  font-size: 12px;
  font-family: Consolas, monospace;
  color: #409eff;
}

.tip-box {
  display: flex;
  gap: 8px;
  padding: 12px;
  background: #fdf6ec;
  border-radius: 6px;
  border-left: 3px solid #e6a23c;
  font-size: 12px;
  color: #606266;
  line-height: 1.6;
}

/* 列表 */
.list-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.list-title {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
}

.filename-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  font-family: Consolas, monospace;
  font-size: 13px;
}

.scale {
  font-size: 12px;
  color: #606266;
  margin-right: 6px;
}

.doc-id {
  font-size: 11px;
  font-family: Consolas, monospace;
  color: #909399;
  background: #f5f7fa;
  padding: 2px 6px;
  border-radius: 3px;
}

.tag-icon {
  margin-right: 4px;
}

.error-detail {
  margin-top: 12px;
}

/* 响应式 */
@media (max-width: 900px) {
  .upload-grid {
    grid-template-columns: 1fr;
  }
  .stats {
    grid-template-columns: repeat(3, 1fr);
  }
}
</style>
