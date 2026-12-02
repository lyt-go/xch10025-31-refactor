<template>
  <div class="modal-backdrop" data-testid="threat-bases-panel" @click.self="emit('close')">
    <div class="panel modal-panel" role="dialog" aria-label="威胁评估宣教依据工作台">
      <header class="panel-head">
        <div>
          <h3>威胁评估 · 宣教发布依据工作台</h3>
          <p class="panel-sub">
            从评估侧查看仍能支撑宣教的签发报告、主题别名命中与可识别的资料引用范围；
            可在候选详情登记「仅内部材料使用」或迟到更正暂停。
          </p>
        </div>
        <button class="btn ghost" data-testid="threat-bases-close" type="button" @click="emit('close')">关闭</button>
      </header>

      <div v-if="loading" class="loading-line">正在汇总评估依据与引用范围…</div>
      <div v-else-if="loadError" class="alert err" role="alert">{{ loadError }}</div>

      <template v-else>
        <!-- 汇总卡片 -->
        <div class="summary-row">
          <article class="sum-card"><span>评估报告</span><strong>{{ bases?.total ?? 0 }}</strong></article>
          <article class="sum-card ok"><span>仍能支撑宣教</span><strong>{{ bases?.supporting_total ?? 0 }}</strong></article>
          <article class="sum-card warn"><span>登记仅内部使用</span><strong>{{ bases?.internal_only_total ?? 0 }}</strong></article>
          <label class="filter-toggle">
            <input v-model="onlySupporting" type="checkbox" data-testid="threat-only-supporting" @change="loadBases" />
            只看仍能支撑宣教的评估
          </label>
          <button class="btn" type="button" data-testid="threat-bases-refresh" @click="loadBases">刷新</button>
        </div>

        <!-- 列表视图 -->
        <div v-if="!selectedId" class="base-list">
          <article
            v-for="item in bases?.items ?? []"
            :key="item.assessment_id"
            class="base-card"
            :class="{ 'base-support': item.still_supporting_publicity, 'base-internal': item.usage_scope === 'internal_only' }"
            :data-testid="`threat-base-${item.assessment_id}`"
          >
            <div class="base-head">
              <strong>{{ item.label }} · {{ item.评估对象 }}</strong>
              <span class="status-chip" :class="item.signed ? 'st-已签发' : 'st-other'">{{ item.status }}</span>
              <span class="scope-chip" :class="item.usage_scope === 'internal_only' ? 'scope-internal' : 'scope-public'">{{ item.usage_scope_label }}</span>
            </div>
            <div class="base-fields">
              <span>威胁类别：{{ item.威胁类别 }}</span>
              <span>程度：{{ item.威胁程度 }}</span>
              <span>评估人：{{ item.评估人 }}</span>
              <span>日期：{{ item.评估日期 || '—' }}</span>
            </div>
            <div class="theme-line">
              命中宣教主题：
              <template v-if="item.matched_themes.length">
                <code v-for="t in item.matched_themes" :key="t.theme">{{ t.theme }}（别名「{{ t.alias_keyword }}」）</code>
              </template>
              <span v-else class="muted">无主题别名命中</span>
            </div>
            <div class="flag-line">
              <span :class="item.usable_for_external ? 'flag-ok' : 'flag-no'">对外可用：{{ item.usable_for_external ? '是' : '否' }}</span>
              <span :class="item.still_supporting_publicity ? 'flag-ok' : 'flag-no'">仍可支撑宣教：{{ item.still_supporting_publicity ? '是' : '否' }}</span>
              <span>引用：核对 {{ item.citation_scope.counts.checks }} ｜ 请求 {{ item.citation_scope.counts.requests }} ｜ 资料 {{ item.citation_scope.counts.materials }}</span>
            </div>
            <div class="base-actions">
              <button class="btn primary small" :data-testid="`threat-detail-${item.assessment_id}`" type="button" @click="openDetail(item.assessment_id)">
                候选详情 / 引用范围 / 用途登记
              </button>
            </div>
          </article>
        </div>

        <!-- 详情视图：候选详情页 + 引用范围 + 治理登记 -->
        <div v-else-if="usage" class="detail-view" data-testid="threat-usage-detail">
          <button class="btn ghost" type="button" data-testid="threat-detail-back" @click="backToList">← 返回依据列表</button>

          <section class="detail-head-card">
            <div class="base-head">
              <strong>{{ usage.assessment['id'] ? `评估报告#${usage.assessment['id']}` : '' }} · {{ usage.assessment['评估对象'] }}</strong>
              <span class="status-chip" :class="usage.assessment.status === '已签发' ? 'st-已签发' : 'st-other'">{{ usage.assessment.status }}</span>
              <span class="scope-chip" :class="usage.workbench?.usage_scope === 'internal_only' ? 'scope-internal' : 'scope-public'">
                {{ usage.workbench?.usage_scope_label ?? '可对外使用' }}
              </span>
            </div>
            <div class="base-fields">
              <span>威胁类别：{{ usage.assessment['威胁类别'] ?? '—' }}</span>
              <span>威胁程度：{{ usage.assessment['威胁程度'] ?? '—' }}</span>
              <span>影响范围：{{ usage.assessment['影响范围'] ?? '—' }}</span>
              <span>评估人：{{ usage.assessment['评估人'] ?? '—' }}</span>
              <span>评估日期：{{ usage.assessment['评估日期'] ?? '—' }}</span>
            </div>
            <p v-if="usage.assessment['备注说明']" class="remark">备注：{{ usage.assessment['备注说明'] }}</p>
            <div v-if="restrictionEvents.length" class="event-log">
              <strong>用途登记记录：</strong>
              <div v-for="(e, i) in restrictionEvents" :key="`r${i}`" class="event-line">
                {{ e.registered_at || e.at }} ｜ {{ e.scope_label || e.scope }} ｜ {{ e.operator || '评估负责人' }}<template v-if="e.reason">：{{ e.reason }}</template>
              </div>
            </div>
            <div v-if="correctionEvents.length" class="event-log correction">
              <strong>更正/暂停记录：</strong>
              <div v-for="(e, i) in correctionEvents" :key="`c${i}`" class="event-line">
                {{ e.corrected_at || e.at }} ｜ 原状态「{{ e.previous_status }}」→ 暂停 ｜ {{ e.operator || '评估端' }}<template v-if="e.reason">：{{ e.reason }}</template>
              </div>
            </div>
          </section>

          <div class="detail-grid">
            <section class="citation-col">
              <h4>可识别的资料引用范围</h4>
              <p class="muted small">限制登记不会删除这里的已确认用途；历史核对与发布依据持续可查。</p>
              <h5>核对记录（{{ scope.counts.checks }}）</h5>
              <div v-if="!scope.checks.length" class="empty-state">暂无核对记录</div>
              <ul v-else class="ref-list">
                <li v-for="c in scope.checks" :key="`chk-${c.check_id}-${c.request_id}`" :data-testid="`citation-check-${c.check_id}`">
                  <strong>{{ c.material_name }}</strong>（资料#{{ c.material_id }}）→ 请求#{{ c.request_id }} / 核对#{{ c.check_id }}
                  <span class="result-tag" :class="c.eligible ? 'result-ok' : 'result-no'">{{ c.result === 'confirmed' ? '通过' : '不通过' }}</span>
                  <span class="channel-tag">{{ c.channel_label }}</span>
                  <span class="muted">{{ c.checked_by }} · {{ c.created_at }}<template v-if="c.used_for_publish"> · 已用于发布</template></span>
                </li>
              </ul>
              <h5>发布请求（{{ scope.counts.requests }}）</h5>
              <div v-if="!scope.requests.length" class="empty-state">暂无发布请求依据</div>
              <ul v-else class="ref-list">
                <li v-for="r in scope.requests" :key="`req-${r.request_id}`">
                  <strong>{{ r.material_name }}</strong>（资料#{{ r.material_id }}）→ 请求#{{ r.request_id }}
                  <span class="status-chip st-已发布">{{ r.status }}</span>
                  <span class="channel-tag">{{ r.channel_label }}</span>
                  <span class="muted">{{ r.published_at }}</span>
                </li>
              </ul>
              <h5>已发布/引用资料（{{ scope.counts.materials + scope.counts.text_references }}）</h5>
              <div v-if="!scope.materials.length && !scope.text_references.length" class="empty-state">暂无资料引用</div>
              <ul v-else class="ref-list">
                <li v-for="m in scope.materials" :key="`mat-${m.material_id}`">
                  <strong>{{ m.material_name }}</strong>（资料#{{ m.material_id }}）
                  <span class="status-chip" :class="m.status === '已发布' ? 'st-已发布' : 'st-other'">{{ m.status }}</span>
                  <span class="muted">{{ m.basis }}</span>
                </li>
                <li v-for="t in scope.text_references" :key="`txt-${t.material_id}`">
                  <strong>{{ t.material_name }}</strong>（资料#{{ t.material_id }}）<span class="muted">{{ t.reference }}</span>
                </li>
              </ul>
            </section>

            <section class="govern-col">
              <h4>用途限制登记</h4>
              <div class="gov-form">
                <label class="tool-field">
                  <span>资料引用用途范围</span>
                  <select v-model="restrictScope" data-testid="restrict-scope">
                    <option value="internal_only">仅内部材料使用（对外宣教不可用）</option>
                    <option value="external">可对外使用（解除仅内部限制）</option>
                  </select>
                </label>
                <label class="tool-field">
                  <span>登记人</span>
                  <input v-model="restrictOperator" data-testid="restrict-operator" placeholder="评估负责人" />
                </label>
                <label class="tool-field">
                  <span>限制原因</span>
                  <textarea v-model="restrictReason" rows="2" data-testid="restrict-reason" placeholder="例如：该签发报告含未公开数据，只供内部材料引用"></textarea>
                </label>
                <button class="btn primary" :data-testid="`restrict-submit-${selectedId}`" type="button" :disabled="busy" @click="submitRestriction">
                  提交用途限制登记
                </button>
              </div>

              <h4 class="correction-title">迟到更正 / 暂停报告</h4>
              <div class="gov-form">
                <label class="tool-field">
                  <span>更正说明</span>
                  <textarea v-model="correctionReason" rows="2" data-testid="correct-reason" placeholder="例如：收到迟到的更正，原结论口径需调整，暂停本报告"></textarea>
                </label>
                <label class="tool-field">
                  <span>登记人</span>
                  <input v-model="correctionOperator" data-testid="correct-operator" placeholder="评估端/评估负责人" />
                </label>
                <label class="check-line">
                  <input v-model="suspend" type="checkbox" data-testid="correct-suspend" />
                  登记后立即暂停（状态转为「需更新」，不再作为新发布依据）
                </label>
                <button class="btn warn-btn" :data-testid="`correct-submit-${selectedId}`" type="button" :disabled="busy" @click="submitCorrection">
                  登记更正并暂停
                </button>
              </div>

              <div v-if="notice" class="alert" :class="`alert-${notice.kind}`" data-testid="threat-panel-message">{{ notice.text }}</div>
            </section>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  publicityApi,
  type BasesResponse,
  type CitationScope,
  type ThreatUsage,
} from '@/api/publicity'

const props = defineProps<{ initialAssessmentId?: number | null }>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'changed'): void
}>()

const loading = ref(true)
const busy = ref(false)
const loadError = ref('')
const bases = ref<BasesResponse | null>(null)
const onlySupporting = ref(false)
const selectedId = ref<number | null>(props.initialAssessmentId ?? null)
const usage = ref<ThreatUsage | null>(null)
const notice = ref<{ kind: 'ok' | 'warn' | 'err'; text: string } | null>(null)

const restrictScope = ref<'internal_only' | 'external'>('internal_only')
const restrictOperator = ref('评估负责人·李雪茹')
const restrictReason = ref('')
const correctionReason = ref('')
const correctionOperator = ref('评估端')
const suspend = ref(true)

const scope = computed<CitationScope>(
  () => usage.value?.citation_scope ?? {
    assessment_id: selectedId.value ?? 0, checks: [], requests: [], materials: [], text_references: [],
    counts: { checks: 0, requests: 0, materials: 0, text_references: 0 }, confirmed_uses_visible: false,
  },
)
const restrictionEvents = computed<Record<string, unknown>[]>(() => {
  const events = usage.value?.assessment?.['usage_restrictions']
  return Array.isArray(events) ? (events as Record<string, unknown>[]) : []
})
const correctionEvents = computed<Record<string, unknown>[]>(() => {
  const events = usage.value?.assessment?.['corrections']
  return Array.isArray(events) ? (events as Record<string, unknown>[]) : []
})

async function loadBases(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    bases.value = await publicityApi.bases(onlySupporting.value)
    if (selectedId.value != null) await loadUsage(selectedId.value)
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '依据工作台读取失败'
  } finally {
    loading.value = false
  }
}

async function loadUsage(aid: number): Promise<void> {
  usage.value = await publicityApi.usage(aid)
}

async function openDetail(aid: number): Promise<void> {
  selectedId.value = aid
  notice.value = null
  try {
    await loadUsage(aid)
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '候选详情读取失败'
  }
}

function backToList(): void {
  selectedId.value = null
  usage.value = null
  notice.value = null
}

async function submitRestriction(): Promise<void> {
  if (selectedId.value == null) return
  busy.value = true
  notice.value = null
  try {
    const res = await publicityApi.restrict(selectedId.value, {
      scope: restrictScope.value,
      reason: restrictReason.value,
      operator: restrictOperator.value,
      role: '评估负责人',
    })
    if (!res.ok) throw new Error(res.message || '限制登记失败')
    notice.value = { kind: 'ok', text: res.message }
    await Promise.all([loadBases(), loadUsage(selectedId.value)])
    emit('changed')
  } catch (error) {
    notice.value = { kind: 'err', text: error instanceof Error ? error.message : '登记失败' }
  } finally {
    busy.value = false
  }
}

async function submitCorrection(): Promise<void> {
  if (selectedId.value == null) return
  busy.value = true
  notice.value = null
  try {
    const res = await publicityApi.correct(selectedId.value, {
      reason: correctionReason.value,
      operator: correctionOperator.value,
      role: '评估端',
      suspend: suspend.value,
    })
    if (!res.ok) throw new Error(res.message || '更正登记失败')
    notice.value = { kind: 'ok', text: res.message }
    correctionReason.value = ''
    await Promise.all([loadBases(), loadUsage(selectedId.value)])
    emit('changed')
  } catch (error) {
    notice.value = { kind: 'err', text: error instanceof Error ? error.message : '更正登记失败' }
  } finally {
    busy.value = false
  }
}

onMounted(loadBases)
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
.panel-sub { margin: 0; font-size: 12.5px; color: #50665e; line-height: 1.7; max-width: 820px; }
.summary-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin: 14px 0; }
.sum-card { background: #f1f5f9; border-radius: 9px; padding: 8px 16px; display: flex; flex-direction: column; gap: 2px; min-width: 120px; }
.sum-card span { font-size: 12px; color: #64748b; }
.sum-card strong { font-size: 22px; color: #1f2937; }
.sum-card.ok { background: #dcfce7; }
.sum-card.ok strong { color: #166534; }
.sum-card.warn { background: #fae8ff; }
.sum-card.warn strong { color: #86198f; }
.filter-toggle { font-size: 13px; color: #334155; display: flex; gap: 6px; align-items: center; margin-left: auto; }
.btn { padding: 7px 14px; border-radius: 6px; border: 1px solid #9eafa4; background: #fff; color: #1f2937; font-size: 13px; cursor: pointer; }
.btn.primary { background: #175849; border-color: #175849; color: #fff; }
.btn.primary:hover:not(:disabled) { background: #1d6b58; }
.btn.warn-btn { background: #b42318; border-color: #b42318; color: #fff; }
.btn.warn-btn:hover:not(:disabled) { background: #912018; }
.btn.ghost { background: transparent; }
.btn.small { padding: 4px 10px; font-size: 12px; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.alert { margin: 10px 0; padding: 9px 12px; border-radius: 7px; font-size: 13px; line-height: 1.6; }
.alert-ok { background: #dcfce7; border: 1px solid #86efac; color: #166534; }
.alert-warn { background: #fef3c7; border: 1px solid #fcd34d; color: #92400e; }
.alert-err { background: #fee2e2; border: 1px solid #fca5a5; color: #991b1b; }
.loading-line { padding: 28px; text-align: center; color: #64748b; }
.base-list { display: flex; flex-direction: column; gap: 10px; }
.base-card { border: 1px solid #d8dee6; border-radius: 9px; padding: 12px 14px; background: #fff; }
.base-support { border-color: #86efac; background: #f7fef9; }
.base-internal { border-color: #e9b8f5; background: #fdf7ff; }
.base-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 6px; }
.base-head strong { font-size: 14px; color: #175849; flex: 1; min-width: 220px; }
.base-fields { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 12.5px; color: #475569; margin-bottom: 6px; }
.theme-line { font-size: 12.5px; color: #50665e; line-height: 1.9; }
.theme-line code { background: #e6ede7; color: #175849; padding: 1px 6px; border-radius: 4px; margin: 0 3px; }
.flag-line { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12.5px; color: #475569; margin: 6px 0; }
.flag-ok { color: #166534; font-weight: 600; }
.flag-no { color: #991b1b; font-weight: 600; }
.base-actions { margin-top: 8px; }
.status-chip, .result-tag, .scope-chip, .channel-tag { display: inline-block; padding: 2px 9px; border-radius: 10px; font-size: 12px; font-weight: 500; white-space: nowrap; }
.st-已签发 { background: #dcfce7; color: #166534; }
.st-已发布 { background: #dcfce7; color: #166534; }
.st-其他, .st-other { background: #fef3c7; color: #92400e; }
.scope-public { background: #e0f2fe; color: #075985; }
.scope-internal { background: #fae8ff; color: #86198f; }
.result-ok { background: #dcfce7; color: #166534; }
.result-no { background: #fee2e2; color: #991b1b; }
.channel-tag { background: #e2e8f0; color: #334155; }
.muted { color: #94a3b8; }
.small { font-size: 12px; }
.detail-view { margin-top: 10px; }
.detail-head-card { border: 1px solid #d8dee6; border-radius: 9px; padding: 12px 14px; margin: 10px 0; background: #fbfdfc; }
.remark { font-size: 12.5px; color: #50665e; margin: 6px 0 0; line-height: 1.7; }
.event-log { margin-top: 8px; font-size: 12.5px; color: #334155; line-height: 1.8; background: #f1f5f9; border-radius: 7px; padding: 8px 10px; }
.event-log.correction { background: #fff1f2; }
.event-line { font-size: 12px; }
.detail-grid { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 18px; }
@media (max-width: 960px) { .detail-grid { grid-template-columns: 1fr; } }
.citation-col h4, .govern-col h4 { font-size: 15px; color: #1f2937; margin: 6px 0 8px; }
.citation-col h5 { font-size: 13px; color: #175849; margin: 12px 0 6px; }
.ref-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.ref-list li { font-size: 12.5px; color: #334155; line-height: 1.7; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 7px; padding: 7px 10px; }
.empty-state { color: #94a3b8; font-size: 12.5px; padding: 12px; text-align: center; border: 1px dashed #cbd5e1; border-radius: 8px; }
.gov-form { display: flex; flex-direction: column; gap: 9px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 9px; padding: 12px; }
.tool-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #50665e; }
.tool-field input, .tool-field select, .tool-field textarea { padding: 7px 10px; border: 1px solid #9eafa4; border-radius: 6px; font-size: 13px; font-family: inherit; width: 100%; box-sizing: border-box; }
.check-line { font-size: 12.5px; color: #334155; display: flex; gap: 6px; align-items: center; }
.correction-title { margin-top: 18px; }
</style>
