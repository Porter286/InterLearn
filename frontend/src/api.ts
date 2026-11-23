import { useEffect, useState } from 'react'

export interface Course {
  code: string
  title: string
  description: string
  topic_count: number
}

export interface Topic {
  slug: string
  title: string
  definition: string
  position: number
  teaching_weeks: number[]
}

export interface CourseDetail extends Course {
  topics: Topic[]
}

export interface TopicConnection {
  relation_type: RelationType
  direction: 'incoming' | 'outgoing' | 'undirected'
  course_code: string
  topic_slug: string
  topic_title: string
  explanation: string
}

export interface TopicDetail extends Topic {
  course_code: string
  description: string
  connections: TopicConnection[]
}

export type RelationType = 'PREREQUISITE_OF' | 'PART_OF' | 'RELATED_TO'

export interface GraphTopic extends Topic {
  id: number
  course_code: string
}

export interface RelationshipFields {
  source_topic_id: number
  target_topic_id: number
  relation_type: RelationType
  explanation: string
}

export interface GraphEdge extends RelationshipFields {
  id: number
  is_example: boolean
}

export interface CourseGraph {
  course: Pick<Course, 'title' | 'code'>
  nodes: GraphTopic[]
  edges: GraphEdge[]
}

export interface Prerequisite {
  topic_id: number
  title: string
  course_code: string
  topic_slug: string
  depth: number
  topic_path: number[]
  relationship_path: number[]
}

export interface Session {
  display_name: string
  email: string
  teacher_courses: string[]
  member_courses: string[]
}

export async function writeApi<T>(path: string, method: 'POST' | 'PUT' | 'DELETE', body?: object): Promise<T> {
  const multipart = body instanceof FormData
  const response = await fetch(`/api${path}`, {
    method,
    headers: body && !multipart ? { 'Content-Type': 'application/json' } : undefined,
    body: multipart ? body : body ? JSON.stringify(body) : undefined,
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    const detail: unknown = error?.detail
    const validation = Array.isArray(detail) ? detail.map(item => String(item.msg)).join(' · ') : ''
    throw new Error(typeof detail === 'string' ? detail : validation || 'Check the form values and try again.')
  }
  return response.status === 204 ? undefined as T : response.json()
}

type Result<T> = { data: T; error?: never } | { data?: never; error: string }

export function useApi<T>(path: string) {
  const [attempt, setAttempt] = useState(0)
  const [response, setResponse] = useState<{ path: string; attempt: number; result: Result<T> }>()

  useEffect(() => {
    const controller = new AbortController()

    async function load() {
      try {
        const response = await fetch(`/api${path}`, { signal: controller.signal })
        if (!response.ok) {
          if (response.status === 401 || response.status === 403) {
            const problem = await response.json().catch(() => null)
            throw new Error(problem?.detail ?? 'This content requires course access.')
          }
          throw new Error(response.status === 404 ? 'This page could not be found.' : 'The course catalogue is unavailable right now.')
        }
        const data: T = await response.json()
        if (!controller.signal.aborted) setResponse({ path, attempt, result: { data } })
      } catch (error) {
        if (!controller.signal.aborted) {
          const message = error instanceof TypeError
            ? 'Could not connect to InterLearn. Check that the API is running.'
            : error instanceof Error ? error.message : 'InterLearn could not load this page.'
          setResponse({ path, attempt, result: { error: message } })
        }
      }
    }

    void load()
    return () => controller.abort()
  }, [path, attempt])

  return {
    result: response?.path === path && response.attempt === attempt ? response.result : undefined,
    retry: () => setAttempt((previous) => previous + 1),
  }
}
