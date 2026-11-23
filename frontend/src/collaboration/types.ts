import type { TopicDetail } from '../api'
import { topicPath } from '../navigation'

export interface TopicContext {
  code: string
  slug: string
}

export const topicBase = ({ code, slug }: TopicContext) => topicPath(code, slug)
export const resourcePath = (context: TopicContext, id: number) => `${topicBase(context)}/resources/${id}`
export const topicContext = (item: TopicDetail): TopicContext => ({ code: item.course_code, slug: item.slug })

export type ResourceKind = 'PDF' | 'VIDEO' | 'CODE' | 'WEBSITE' | 'OTHER'
export interface ResourceVersion {
  id: number
  version: number
  source_url: string | null
  media_type: string
  is_hosted: boolean
  created_at: string
  sha256: string | null
  byte_size: number | null
  page_count: number | null
  duration_ms: number | null
}

export interface Resource {
  id: number
  resource_id: number
  title: string
  kind: ResourceKind
  rationale: string | null
  learning_order: number
  difficulty: number | null
  recommended_version: ResourceVersion
}

export interface ResourceDetail extends Resource {
  versions: ResourceVersion[]
}

export type Rect = { x: number; y: number; width: number; height: number }
export interface Anchor {
  id: number
  kind: 'PDF' | 'VIDEO'
  page: number | null
  quote: string | null
  rect: Rect | null
  timestamp_ms: number | null
  version_id: number
  association_id: number
}

export type AnchorDraft = { kind: 'PDF'; page: number; quote?: string; rect?: Rect } |
  { kind: 'VIDEO'; timestamp_ms: number }

export interface Annotation {
  id: number
  body: string
  author: string
  created_at: string
  anchor: Anchor
}

export interface Answer {
  id: number
  body: string
  author: string
  can_edit: boolean
  created_at: string
  updated_at: string | null
  verification: { teacher: string; created_at: string } | null
}

export interface Question {
  id: number
  title: string
  body: string
  author: string
  can_edit: boolean
  created_at: string
  updated_at: string | null
  association_id: number | null
  version_id: number | null
  anchor: Anchor | null
}

export interface QuestionDetail extends Question { answers: Answer[] }

export interface Approval {
  course_code: string
  decision: 'APPROVED' | 'REJECTED' | null
  comment: string | null
  reviewed_at: string | null
  reviewer: string | null
}

export const proposalKinds = {
  CREATE_TOPIC: 'Add a topic',
  UPDATE_TOPIC: 'Edit a topic',
  CREATE_RELATIONSHIP: 'Add a relationship',
  UPDATE_RELATIONSHIP: 'Edit a relationship',
  RESOURCE_RECOMMENDATION: 'Recommend a resource',
} as const

export type ProposalKind = keyof typeof proposalKinds
export interface Proposal {
  id: number
  origin_course: string
  kind: ProposalKind
  status: 'PENDING' | 'PARTIALLY_APPROVED' | 'APPROVED' | 'REJECTED' | 'STALE'
  change: Record<string, unknown>
  rationale: string
  created_at: string
  proposer: string
  approvals: Approval[]
  affected_topics: Array<{ id: number; title: string; slug: string; course_code: string }>
  outcome: { course_code: string } & (
    { kind: 'topic'; topic_slug: string; version: number } |
    { kind: 'relationship'; relationship_id: number } |
    { kind: 'resource'; topic_slug: string; association_id: number; version_id: number }
  ) | null
  outcome_reason: string | null
}

export const timecode = (ms: number) => {
  const seconds = Math.floor(ms / 1000)
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

export const dateLabel = (value: string) => new Date(value).toLocaleString()
