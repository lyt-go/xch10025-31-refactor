/** 宣教发布核对与威胁评估依据工作台的接口封装。 */
import { request } from './client'
import type { EntryRow } from '@/data/types'

export type Channel = 'external' | 'internal'

export interface CandidateMatch {
  rule: string
  theme: string
  match_field: string
  alias_keyword: string
  matched_value: string
  matched: boolean
  reason: string
}

export interface CandidateBlocker {
  code: string
  message: string
}

export interface Candidate {
  assessment_id: number
  module: string
  entity: string
  label: string
  评估对象: string
  威胁类别: string
  威胁程度: string
  影响范围: string
  评估人: string
  评估日期: string
  status: string
  usage_scope: string
  usage_scope_label: string
  restriction: { scope?: string; scope_label?: string; reason?: string; operator?: string } | null
  match: CandidateMatch
  signed: boolean
  eligible: boolean
  result: 'confirmed' | 'rejected' | string
  blockers: CandidateBlocker[]
  reasons: string[]
  snapshot: EntryRow
}

export interface CandidateView {
  theme: string
  alias_keywords: string[]
  channel: Channel
  channel_label: string
  candidates: Candidate[]
  usable_assessment_ids: number[]
  matched_assessment_ids: number[]
  total: number
  usable_total: number
  ok?: boolean
  material?: EntryRow
}

export interface CheckRecord {
  id: number
  seq?: number
  request_id: number
  material_id: number
  assessment_id: number
  assessment_label: string
  theme: string
  channel: Channel
  channel_label: string
  result: 'confirmed' | 'rejected' | string
  eligible: boolean
  match: CandidateMatch
  evaluation?: { reasons?: string[]; [key: string]: unknown }
  candidate_status_at_check: string
  candidate_usage_scope_at_check: string
  candidate_snapshot: EntryRow
  checkers: string[]
  checked_by: string
  check_roles: string[]
  note: string
  accepted: boolean
  created_at: string
  used_for_publish?: boolean
  published_at?: string
}

export interface PublishBasis {
  assessment_id: number
  assessment_label?: string
  assessment_status?: string
  request_id?: number | null
  check_id?: number | null
  source?: string
  channel?: string
  published_at?: string
  [key: string]: unknown
}

export interface PublicationRequest {
  id: number
  material_id: number
  material_name: string
  theme: string
  audience: string
  channel: Channel
  channel_label: string
  status: '核对中' | '依据已核' | '待重新确认' | '已发布' | string
  operator: string
  role: string
  note: string
  primary_assessment_id: number | null
  current_basis_id: number | null
  checks: CheckRecord[]
  publish_basis: PublishBasis | null
  hold_message: string
  created_at: string
  updated_at: string
}

export interface PublicityDetail {
  ok: boolean
  material: EntryRow
  theme: string
  requests: PublicationRequest[]
  active_request: PublicationRequest | null
  candidates: CandidateView
}

export interface CitationRef {
  check_id?: number
  request_id?: number
  material_id: number
  material_name: string
  theme?: string
  channel?: string
  channel_label?: string
  result?: string
  eligible?: boolean
  checked_by?: string
  created_at?: string
  used_for_publish?: boolean
  published_at?: string
  status?: string
  publish_date?: string
  basis?: string
  reference?: string
}

export interface CitationScope {
  assessment_id: number
  checks: CitationRef[]
  requests: CitationRef[]
  materials: CitationRef[]
  text_references: CitationRef[]
  counts: { checks: number; requests: number; materials: number; text_references: number }
  confirmed_uses_visible: boolean
}

export interface ThreatBase {
  assessment_id: number
  label: string
  评估对象: string
  威胁类别: string
  威胁程度: string
  评估人: string
  评估日期: string
  status: string
  signed: boolean
  corrected_or_suspended: boolean
  usage_scope: string
  usage_scope_label: string
  restriction: { scope?: string; scope_label?: string; reason?: string; operator?: string; registered_at?: string } | null
  matched_themes: { theme: string; alias_keyword: string }[]
  usable_external_themes: string[]
  usable_internal_themes: string[]
  still_supporting_publicity: boolean
  usable_for_external: boolean
  citation_scope: CitationScope
}

export interface BasesResponse {
  items: ThreatBase[]
  total: number
  supporting_total: number
  internal_only_total: number
}

export interface ThreatUsage {
  ok: boolean
  assessment: EntryRow
  assessment_id: number
  workbench: ThreatBase | null
  citation_scope: CitationScope
}

export interface WorkflowResult<T = unknown> {
  ok: boolean
  message: string
  request?: PublicationRequest
  check?: CheckRecord
  entry?: EntryRow | null
  basis?: string | null
  citation_scope?: CitationScope
  [key: string]: unknown
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const data = await response.json()
      detail = data?.detail ?? data?.message ?? detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  const data = (await response.json().catch(() => ({}))) as T & { detail?: string }
  if (!response.ok) {
    throw new Error((data as { detail?: string }).detail ?? `接口返回 ${response.status}`)
  }
  return data
}

export const publicityApi = {
  candidates(materialId: number, channel?: Channel): Promise<CandidateView> {
    const query = channel ? `?channel=${encodeURIComponent(channel)}` : ''
    return getJson<CandidateView>(`/api/public_education/${materialId}/candidates${query}`)
  },
  detail(materialId: number): Promise<PublicityDetail> {
    return getJson<PublicityDetail>(`/api/public_education/${materialId}/publicity-detail`)
  },
  createRequest(materialId: number, body: { channel: Channel; operator?: string; role?: string; note?: string }): Promise<WorkflowResult<{ request: PublicationRequest }>> {
    return postJson(`/api/public_education/${materialId}/requests`, body)
  },
  verifyMaterial(materialId: number, body: {
    assessment_id: number
    channel?: Channel
    operator?: string
    role?: string
    checkers?: string[]
    note?: string
  }): Promise<WorkflowResult<{ request: PublicationRequest; check: CheckRecord }>> {
    return postJson(`/api/public_education/${materialId}/verify`, body)
  },
  getRequest(requestId: number): Promise<{ ok: boolean; request: PublicationRequest }> {
    return getJson(`/api/publication-requests/${requestId}`)
  },
  registerCheck(requestId: number, body: {
    assessment_id: number
    channel?: Channel
    operator?: string
    role?: string
    checkers?: string[]
    note?: string
  }): Promise<WorkflowResult<{ request: PublicationRequest; check: CheckRecord }>> {
    return postJson(`/api/publication-requests/${requestId}/checks`, body)
  },
  submitRequest(requestId: number, body: Record<string, unknown> = { action: '发布资料' }): Promise<WorkflowResult<{ request: PublicationRequest }>> {
    return postJson(`/api/publication-requests/${requestId}/submit`, body)
  },
  publishMaterial(materialId: number, body: Record<string, unknown> = { action: '发布资料' }): Promise<WorkflowResult> {
    return postJson(`/api/public_education/${materialId}/publish`, body)
  },
  bases(onlySupporting = false): Promise<BasesResponse> {
    return getJson(`/api/threat_assessment/publicity-bases?only_supporting=${onlySupporting ? 'true' : 'false'}`)
  },
  usage(assessmentId: number): Promise<ThreatUsage> {
    return getJson(`/api/threat_assessment/${assessmentId}/publicity-usage`)
  },
  restrict(assessmentId: number, body: { scope: 'internal_only' | 'external'; reason?: string; operator?: string; role?: string }): Promise<WorkflowResult> {
    return postJson(`/api/threat_assessment/${assessmentId}/usage-restriction`, body)
  },
  correct(assessmentId: number, body: { reason?: string; operator?: string; role?: string; suspend?: boolean }): Promise<WorkflowResult> {
    return postJson(`/api/threat_assessment/${assessmentId}/corrections`, body)
  },
}
