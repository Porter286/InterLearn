import { BookOpen, ChevronRight, Database, GitFork, Layers3, Network, Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import type { Course, CourseDetail } from './api'
import { useAuth } from './auth'
import { DataView } from './DataView'
import { coursePath, explorerPath, topicPath } from './navigation'
import { nextTopicPosition, TopicEditor } from './TopicEditor'

export function Breadcrumbs({ courseCode, topicTitle }: { courseCode: string; topicTitle?: string }) {
  return <nav aria-label="Breadcrumb" className="breadcrumb flex flex-wrap items-center gap-2">
    <Link to="/dashboard">Dashboard</Link>
    <ChevronRight size={14} aria-hidden="true" />
    {topicTitle ? <>
      <Link to={coursePath(courseCode)}>{courseCode}</Link>
      <ChevronRight size={14} aria-hidden="true" />
      <span aria-current="page">{topicTitle}</span>
    </> : <span aria-current="page">{courseCode}</span>}
  </nav>
}

function CourseIcon({ code }: { code: string }) {
  const Icon = code === 'SOE206TC' ? Database : code === 'AIP202TC' ? GitFork : BookOpen
  return <span className={`course-icon ${code === 'AIP202TC' ? 'course-icon-teal' : ''}`}>
    <Icon size={24} strokeWidth={1.7} aria-hidden="true" />
  </span>
}

export function Dashboard() {
  return <>
    <header className="intro"><h1>Dashboard</h1></header>
    <DataView<Course[]> path="/courses">
      {courses => courses.length ? (
        <ul aria-label="Available courses" className="course-grid grid gap-5 md:grid-cols-2">
          {courses.map(course => <li key={course.code} className="course-card">
            <Link to={coursePath(course.code)}>
              <div className="flex items-center justify-between gap-3">
                <CourseIcon code={course.code} />
                <span className="course-code">{course.code}</span>
              </div>
              <h2>{course.title}</h2>
              <p>{course.description}</p>
              <div className="card-footer flex items-center justify-between gap-3">
                <span className="flex items-center gap-2">
                  <Layers3 size={16} aria-hidden="true" />
                  {course.topic_count} {course.topic_count === 1 ? 'topic' : 'topics'}
                </span>
                <span className="card-action">View course</span>
              </div>
            </Link>
          </li>)}
        </ul>
      ) : <p className="state-panel">No courses are available yet.</p>}
    </DataView>
  </>
}

export function WeekLabels({ weeks }: { weeks: number[] }) {
  return <span className="topic-week-labels">
    {weeks.length ? weeks.map(week => (
      <span className={`teaching-week teaching-week-${week === 0 ? 'zero' : (week - 1) % 8}`} key={week}>Week {week}</span>
    )) : <span className="teaching-week">Unassigned</span>}
  </span>
}

function CourseTopics({ course }: { course: CourseDetail }) {
  const [query, setQuery] = useSearchParams()
  const weeks = [...new Set(course.topics.flatMap(topic => topic.teaching_weeks))].sort((a, b) => a - b)
  const requested = query.get('week')
  const selected = weeks.find(week => String(week) === requested)
  const topics = selected === undefined ? course.topics : course.topics
    .filter(topic => topic.teaching_weeks.includes(selected))
    .sort((a, b) => a.position - b.position || a.slug.localeCompare(b.slug))
  function showWeek(week?: number) {
    setQuery(previous => {
      const next = new URLSearchParams(previous)
      if (week === undefined) next.delete('week')
      else next.set('week', String(week))
      return next
    })
  }

  return <section id="topics" aria-labelledby="topic-list-title">
    <div className="topic-list-heading">
      <h2 id="topic-list-title" className="section-heading">Topics</h2>
      {course.topics.length > 0 && <div className="week-filters" role="group" aria-label="Filter topics by teaching week">
        <button aria-pressed={selected === undefined} onClick={() => showWeek()}>All</button>
        {weeks.map(week => <button key={week} aria-pressed={selected === week}
          onClick={() => showWeek(week)}>Week {week}</button>)}
      </div>}
    </div>
    {topics.length ? <ul className="topic-list">
      {topics.map(topic => <li key={topic.slug}>
        <Link to={topicPath(course.code, topic.slug)} className="flex items-center justify-between gap-4">
          <div>
            <div className="topic-title-line"><WeekLabels weeks={topic.teaching_weeks} /><h3>{topic.title}</h3></div>
            <p>{topic.definition}</p>
          </div>
          <ChevronRight size={18} aria-hidden="true" className="shrink-0" />
        </Link>
      </li>)}
    </ul> : <p className="state-panel">This course has no topics yet.</p>}
  </section>
}

export function CoursePage() {
  const { courseCode = '' } = useParams()
  const { session } = useAuth()
  const [editingCourse, setEditingCourse] = useState<string>()
  const [saved, setSaved] = useState<{ course: string; slug: string }>()
  const canTeach = session?.teacher_courses.includes(courseCode) ?? false
  const editorOpen = canTeach && editingCourse === courseCode

  return <DataView<CourseDetail> path={coursePath(courseCode)}>
    {(course, reload) => <>
      <Breadcrumbs courseCode={course.code} />
      <header className="intro course-heading">
        <div className="course-title-lockup"><CourseIcon code={course.code} /><h1>{course.title}</h1></div>
        <div className="topic-actions-bar">
          {canTeach && <button type="button" className="secondary-action" aria-expanded={editorOpen}
            aria-controls={editorOpen ? 'course-topic-editor' : undefined} onClick={() => {
              setSaved(undefined)
              setEditingCourse(editorOpen ? undefined : course.code)
            }}>
            <Plus size={17} aria-hidden="true" /> Add topic
          </button>}
          <Link className="primary-action" to={explorerPath(course.code)}>
            <Network size={18} aria-hidden="true" /> Open Knowledge Explorer
          </Link>
        </div>
      </header>
      {saved?.course === course.code && <p className="topic-editor-notice" role="status">
        Topic added. <Link className="underline" to={topicPath(course.code, saved.slug)}>View topic</Link>
      </p>}
      {editorOpen && <div className="detail-panel topic-edit-panel" id="course-topic-editor">
        <TopicEditor key={course.code} code={course.code} position={nextTopicPosition(course.topics)}
          onCancel={() => setEditingCourse(undefined)} onSaved={slug => {
            setEditingCourse(undefined)
            setSaved({ course: course.code, slug })
            reload()
          }} />
      </div>}
      <CourseTopics course={course} />
    </>}
  </DataView>
}
