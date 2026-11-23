import type { TopicConnection } from './api'

export function coursePath(code: string) {
  return `/courses/${encodeURIComponent(code)}`
}

export function topicPath(courseCode: string, slug: string) {
  return `${coursePath(courseCode)}/topics/${encodeURIComponent(slug)}`
}

export function topicQuestionsPath(courseCode: string, slug: string, question?: number) {
  const path = `${topicPath(courseCode, slug)}/questions`
  return question === undefined ? path : `${path}?question=${question}`
}

export function topicContributionsPath(courseCode: string, slug: string) {
  return `${topicPath(courseCode, slug)}/contributions`
}

export function explorerPath(courseCode: string, topicSlug?: string) {
  const path = `${coursePath(courseCode)}/explorer`
  return topicSlug ? `${path}?topic=${encodeURIComponent(topicSlug)}` : path
}

export function connectionLabel(connection: TopicConnection) {
  switch (connection.relation_type) {
    case 'PART_OF': return connection.direction === 'outgoing' ? 'Part of' : 'Includes'
    case 'PREREQUISITE_OF': return connection.direction === 'outgoing' ? 'Prerequisite for' : 'Requires'
    case 'RELATED_TO': return 'Related to'
  }
}
