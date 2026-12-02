<template>
  <div class="modal-backdrop" data-testid="publicity-panel" @click.self="emit('close')">
    <div class="panel modal-panel" role="dialog" aria-label="宣教发布核对">
      <header class="panel-head">
        <div>
          <h3>宣教发布核对 · {{ detail?.material?.['资料名称'] ?? `资料#${materialId}` }}</h3>
          <p class="panel-sub">
            资料#{{ materialId }} ｜ 主题：{{ detail?.theme ?? '—' }} ｜
            受众：{{ detail?.material?.['目标受众'] ?? '—' }} ｜
            发布日期：{{ detail?.material?.['发布日期'] || '未填写' }} ｜
            当前状态：
            <span class="status-chip" :class="`st-${String(detail?.material?.status ?? '')}`">{{ detail?.material?.status ?? '—' }}</span>
            <template v-if="publishedBasis"> ｜ 已记录依据：<strong>{{ publishedBasis }}</strong></template>
          </p>
        </div>
        <button class="btn ghost" data-testid="publicity-panel-close" type="button" @click="emit('close')">关闭</button>
      </header>

      <div v-if="loading" class="loading-line">正在重新打开待发资料详情…</div>
      <div v-else-if="loadError" class="alert err" role="alert">{{ loadError }}</div>

      <template v-else-if="detail">
        <div class="toolbar">
          <label class="tool-field">
            <span>稿件用途渠道</span>
            <select v-model="channel" data-testid="publicity-channel" @change="refreshCandidates">
              <option value="external">对外发布（社会公众）</option>
              <option value="internal">内部材料（内部流程）</option>
            </select>
          </label>
          <label class="tool-field">
            <span>核对人</span>
            <input v-model="operator" data-testid="publicity-operator" placeholder="宣教编辑/评估负责人" />
          </label>
          <button class="btn primary" data-testid="publicity-create-request" type="button" :disabled="busy" @click="createRequest">
            新建发布请求
          </button>
          <button class="btn" type="button" :disabled="busy" @click="refresh">刷新核对</button>
        </div>

        <div v-if="notice" class="alert" :class="`alert-${notice.kind}`" data-testid="publicity-message">
          {{ notice.text }}
        </div>

        <section class="request-bar">
          <label class="tool-field grow">
            <span>本资料的发布请求（核对记录与请求强绑定，互不挪用）</span>
            <select v-if="detail.requests.length" v-model.number="selectedRid" data-testid="publicity-request-select">
              <option v-for="r in detail.requests" :key="r.id" :value="r.id">
                请求#{{ r.id }}（{{ r.channel_label }}）｜ {{ r.status }} ｜ 主候选：{{ r.primary_assessment_id ? `评估报告#${r.primary_assessment_id}` : '无' }}
              </option>
            </select>
            <input v-else value="尚未建立发布请求，核对候选时会自动建立" disabled />
          </label>
          <div v-if="selectedRequest" class="request-meta">
            <span class="status-chip" :class="reqStatusClass(selectedRequest.status)">{{ selectedRequest.status }}</span>
            <span>当前依据：{{ selectedRequest.current_basis_id ? `评估报告#${selectedRequest.current_basis_id}` : '未确认' }}</span>
            <span>已受理核对：{{ selectedRequest.checks.length }} 条</span>
          </div>
        </section>

        <div v-if="selectedRequest?.hold_message" class="alert warn" data-testid="hold-message">
          {{ selectedRequest.hold_message }}
        </div>

        <div class="body-grid">
          <section class="candidate-col">
            <h4>评估候选入口 <small>（主题别名 + 已签发 + 用途规则实时核验）</small></h4>
            <p class="alias-line">
              主题「{{ candidateView?.theme ?? detail.theme }}」别名关键词：
              <code v-for="kw in candidateView?.alias_keywords ?? []" :key="kw">{{ kw }}</code>
              ｜ 渠道：{{ candidateView?.channel_label ?? channel }}
              ｜ 可用候选 {{ candidateView?.usable_total ?? 0 }} / {{ candidateView?.total ?? 0 }}
            </p>
            <div class="candidate-list">
              <article
                v-for="c in candidateView?.candidates ?? []"
                :key="c.assessment_id"
                class="candidate-card"
                :class="{ 'candidate-ok': c.eligible, 'candidate-bad': !c.eligible }"
                :data-testid="`candidate-${c.assessment_id}`"
              >
                <div class="candidate-head">
                  <strong>{{ c.label }} · {{ c.评估对象 }}</strong>
                  <span class="status-chip" :class="c.status === '已签发' ? 'st-已签发' : 'st-other'">{{ c.status }}</span>
                  <span class="scope-chip" :class="c.usage_scope === 'internal_only' ? 'scope-internal' : 'scope-public'">{{ c.usage_scope_label }}</span>
                </div>
                <div class="candidate-fields">
                  <span>威胁类别：{{ c.威胁类别 || '—' }}</span>
                  <span>程度：{{ c.威胁程度 || '—' }}</span>
                  <span>评估人：{{ c.评估人 || '—' }}</span>
                  <span>日期：{{ c.评估日期 || '—' }}</span>
                </div>
                <p class="match-reason" :class="{ matched: c.match.matched }">{{ c.match.reason }}</p>
                <div v-if="c.eligible" class="eligibility ok">✓ 满足主题别名、签发状态与{{ candidateView?.channel_label ?? channel }}用途规则，可作本稿件依据</div>
                <ul v-else class="blocker-list">
                  <li v-for="(b, i) in c.blockers" :key="i">✗ {{ b.message }}</li>
                </ul>
                <div class="candidate-actions">
                  <button
                    class="btn primary small"
                    :data-testid="`verify-candidate-${c.assessment_id}`"
                    type="button"
                    :disabled="busy"
                    @click="verifyCandidate(c)"
                  >
                    核对该候选并登记到本请求
                  </button>
                </div>
              </article>
            </div>
          </section>

          <section class="check-col">
            <h4>已受理核对记录 <small>（保留当时看到的候选与结果）</small></h4>
            <div v-if="!selectedRequest || !selectedRequest.checks.length" class="empty-state">
              还没有核对记录。从左侧候选入口核对后，记录会登记到当前发布请求。
            </div>
            <ol v-else class="check-list">
              <li
                v-for="chk in [...selectedRequest.checks].reverse()"
                :key="chk.id"
                class="check-card"
                :data-testid="`check-${chk.id}`"
                :class="{ 'check-confirmed': chk.result === 'confirmed', 'check-rejected': chk.result !== 'confirmed' }"
              >
                <div class="check-head">
                  <strong>核对#{{ chk.id }} · {{ chk.assessment_label }}</strong>
                  <span class="result-tag" :class="chk.eligible ? 'result-ok' : 'result-no'">
                    {{ chk.result === 'confirmed' ? '核对通过' : '核对不通过' }}
                  </span>
                  <span v-if="chk.used_for_publish" class="used-tag">已用于发布</span>
                </div>
                <div class="check-line">核对时状态：<strong>{{ chk.candidate_status_at_check }}</strong>
                  （快照：{{ chk.candidate_snapshot?.status ?? '—' }}）｜ 渠道：{{ chk.channel_label }}</div>
                <div class="check-line">核对人：{{ chk.checkers.join('、') || chk.checked_by || '—' }} ｜ {{ chk.created_at }}</div>
                <div v-if="chk.note" class="check-note">备注：{{ chk.note }}</div>
                <div v-if="chk.evaluation?.reasons?.length" class="check-blockers">
                  <span v-for="(reason, i) in chk.evaluation.reasons" :key="i">• {{ reason }}<br /></span>
                </div>
              </li>
            </ol>

            <div class="submit-box">
              <button class="btn primary big" data-testid="publicity-submit" type="button" :disabled="busy || !selectedRequest" @click="submit">
                从原稿提交发布（接用本请求已核依据）
              </button>
              <p class="hint">
                若本请求曾核主候选已被更正/暂停且未重新确认，发布会暂缓并给出重新确认回执；
                在同一份原稿上核对新候选后可再次提交。
              </p>
            </div>
          </section>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  publicityApi,
  type Candidate,
  type CandidateView,
  type Channel,
  type PublicationRequest,
  type PublicityDetail,
} from '@/api/publicity'

const props = defineProps<{ materialId: number }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'published'): void
}>()

const loading = ref(true)
const busy = ref(false)
const loadError = ref('')
const detail = ref<PublicityDetail | null>(null)
const candidateView = ref<CandidateView | null>(null)
const channel = ref<Channel>('external')
const operator = ref('宣教编辑')
const selectedRid = ref<number | null>(null)
const notice = ref<{ kind: 'ok' | 'warn' | 'err'; text: string } | null>(null)

const selectedRequest = computed<PublicationRequest | null>(() => {
  if (!detail.value) return null
  return detail.value.requests.find((r) => r.id === selectedRid.value) ?? detail.value.active_request
})

const publishedBasis = computed(() => {
  const row = detail.value?.material
  return row ? (row['发布依据'] as string | undefined) ?? '' : ''
})

function reqStatusClass(status: string): string {
  if (status === '已发布') return 'st-已发布'
  if (status === '待重新确认') return 'st-待更新'
  if (status === '依据已核') return 'st-已签发'
  return 'st-制作中'
}

async function refreshCandidates(): Promise<void> {
  candidateView.value = await publicityApi.candidates(props.materialId, channel.value)
}

async function refresh(): Promise<void> {
  loadError.value = ''
  try {
    detail.value = await publicityApi.detail(props.materialId)
    if (selectedRid.value == null && detail.value.active_request) {
      selectedRid.value = detail.value.active_request.id
    }
    await refreshCandidates()
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '详情读取失败'
  } finally {
    loading.value = false
  }
}

async function createRequest(): Promise<void> {
  busy.value = true
  notice.value = null
  try {
    const res = await publicityApi.createRequest(props.materialId, {
      channel: channel.value,
      operator: operator.value,
      role: '宣教编辑',
    })
    if (!res.ok || !res.request) throw new Error(res.message || '发布请求建立失败')
    selectedRid.value = res.request.id
    notice.value = { kind: 'ok', text: res.message }
    await refresh()
  } catch (error) {
    notice.value = { kind: 'err', text: error instanceof Error ? error.message : '建立请求失败' }
  } finally {
    busy.value = false
  }
}

async function ensureRequestId(): Promise<number> {
  const existing = selectedRequest.value
  if (existing) return existing.id
  const res = await publicityApi.createRequest(props.materialId, {
    channel: channel.value,
    operator: operator.value,
    role: '宣教编辑',
  })
  if (!res.ok || !res.request) throw new Error(res.message || '发布请求建立失败')
  selectedRid.value = res.request.id
  return res.request.id
}

async function verifyCandidate(candidate: Candidate): Promise<void> {
  busy.value = true
  notice.value = null
  try {
    const rid = await ensureRequestId()
    const checkers = operator.value ? [operator.value] : undefined
    const res = await publicityApi.registerCheck(rid, {
      assessment_id: candidate.assessment_id,
      channel: channel.value,
      operator: operator.value,
      role: '候选核对',
      checkers,
      note: `评估候选入口核对：${candidate.label}`,
    })
    if (!res.ok) throw new Error(res.message || '核对登记失败')
    notice.value = { kind: candidate.eligible ? 'ok' : 'warn', text: res.message }
    await refresh()
  } catch (error) {
    notice.value = { kind: 'err', text: error instanceof Error ? error.message : '核对失败' }
  } finally {
    busy.value = false
  }
}

async function submit(): Promise<void> {
  const rid = selectedRequest.value?.id
  if (!rid) {
    notice.value = { kind: 'err', text: '请先建立发布请求并核对候选' }
    return
  }
  busy.value = true
  notice.value = null
  try {
    const res = await publicityApi.submitRequest(rid, {
      action: '发布资料',
      channel: channel.value,
      operator: operator.value,
    })
    notice.value = {
      kind: res.ok ? 'ok' : 'warn',
      text: res.message,
    }
    if (res.ok) emit('published')
    await refresh()
  } catch (error) {
    notice.value = { kind: 'err', text: error instanceof Error ? error.message : '提交失败' }
  } finally {
    busy.value = false
  }
}

onMounted(refresh)
</script>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 24px 16px;
  z-index: 60;
  overflow-y: auto;
}
.modal-panel {
  width: min(1180px, 100%);
  max-height: calc(100vh - 48px);
  overflow-y: auto;
  background: #fff;
  border-radius: 12px;
  box-shadow: 0 20px 60px rgba(15, 23, 42, 0.3);
  padding: 18px 20px 22px;
}
.panel-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; border-bottom: 1px solid #e2e8f0; padding-bottom: 12px; }
.panel-head h3 { margin: 0 0 6px; font-size: 18px; color: #175849; }
.panel-sub { margin: 0; font-size: 12.5px; color: #50665e; line-height: 1.7; }
.toolbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin: 14px 0 10px; }
.tool-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #50665e; }
.tool-field.grow { flex: 1; min-width: 260px; }
.tool-field input, .tool-field select { padding: 7px 10px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 13px; min-width: 180px; }
.btn { padding: 7px 14px; border-radius: 6px; border: 1px solid #9eafa4; background: #fff; color: #1f2937; font-size: 13px; cursor: pointer; }
.btn.primary { background: #175849; border-color: #175849; color: #fff; }
.btn.primary:hover:not(:disabled) { background: #1d6b58; }
.btn.ghost { background: transparent; }
.btn.small { padding: 4px 10px; font-size: 12px; }
.btn.big { padding: 10px 22px; font-size: 14px; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.alert { margin: 8px 0; padding: 9px 12px; border-radius: 7px; font-size: 13px; line-height: 1.6; border: 1px solid transparent; }
.alert-ok { background: #dcfce7; border-color: #86efac; color: #166534; }
.alert-warn { background: #fef3c7; border-color: #fcd34d; color: #92400e; }
.alert-err { background: #fee2e2; border-color: #fca5a5; color: #991b1b; }
.loading-line { padding: 28px; text-align: center; color: #64748b; }
.request-bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; background: #f1f5f9; border-radius: 8px; padding: 10px 12px; margin: 10px 0; }
.request-meta { display: flex; flex-wrap: wrap; gap: 10px; font-size: 12.5px; color: #334155; align-items: center; }
.status-chip, .result-tag, .scope-chip, .used-tag { display: inline-block; padding: 2px 9px; border-radius: 10px; font-size: 12px; font-weight: 500; white-space: nowrap; }
.st-已发布, .st-已签发 { background: #dcfce7; color: #166534; }
.st-待更新 { background: #fee2e2; color: #991b1b; }
.st-制作中, .st-other { background: #fef3c7; color: #92400e; }
.scope-public { background: #e0f2fe; color: #075985; }
.scope-internal { background: #fae8ff; color: #86198f; }
.body-grid { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 16px; margin-top: 12px; }
@media (max-width: 960px) { .body-grid { grid-template-columns: 1fr; } }
.candidate-col h4, .check-col h4 { margin: 4px 0 8px; font-size: 15px; color: #1f2937; }
.candidate-col h4 small, .check-col h4 small { font-size: 11.5px; color: #94a3b8; font-weight: normal; }
.alias-line { font-size: 12px; color: #50665e; margin: 0 0 10px; line-height: 1.8; }
.alias-line code { background: #e6ede7; color: #175849; padding: 1px 6px; border-radius: 4px; margin: 0 2px; }
.candidate-list { display: flex; flex-direction: column; gap: 10px; max-height: 46vh; overflow-y: auto; padding-right: 4px; }
.candidate-card { border: 1px solid #d8dee6; border-radius: 9px; padding: 11px 12px; background: #fff; }
.candidate-ok { border-color: #86efac; background: #f7fef9; }
.candidate-bad { border-color: #f3c0c0; background: #fffafa; }
.candidate-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 6px; }
.candidate-head strong { font-size: 13.5px; color: #175849; flex: 1; min-width: 200px; }
.candidate-fields { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 12px; color: #475569; margin-bottom: 6px; }
.match-reason { font-size: 12.5px; color: #991b1b; margin: 4px 0; line-height: 1.6; }
.match-reason.matched { color: #166534; }
.eligibility.ok { font-size: 12.5px; color: #166534; background: #dcfce7; border-radius: 6px; padding: 6px 9px; margin: 6px 0; }
.blocker-list { margin: 6px 0; padding-left: 18px; font-size: 12.5px; color: #991b1b; line-height: 1.7; }
.candidate-actions { margin-top: 8px; }
.empty-state { color: #94a3b8; font-size: 13px; padding: 18px; text-align: center; border: 1px dashed #cbd5e1; border-radius: 8px; }
.check-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; max-height: 40vh; overflow-y: auto; }
.check-card { border: 1px solid #d8dee6; border-radius: 9px; padding: 10px 12px; background: #fbfdfc; }
.check-confirmed { border-left: 4px solid #22c55e; }
.check-rejected { border-left: 4px solid #ef4444; }
.check-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 5px; }
.check-head strong { font-size: 13px; color: #1f2937; flex: 1; min-width: 180px; }
.result-ok { background: #dcfce7; color: #166534; }
.result-no { background: #fee2e2; color: #991b1b; }
.used-tag { background: #dbeafe; color: #1d4ed8; }
.check-line { font-size: 12px; color: #475569; line-height: 1.7; }
.check-note { font-size: 12px; color: #50665e; margin-top: 3px; }
.check-blockers { font-size: 12px; color: #991b1b; margin-top: 4px; line-height: 1.6; }
.submit-box { margin-top: 14px; padding-top: 12px; border-top: 1px solid #e2e8f0; }
.hint { font-size: 11.5px; color: #94a3b8; line-height: 1.7; margin: 8px 0 0; }
</style>
