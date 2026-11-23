import { lazy, Suspense, useEffect } from 'react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { CoursePage, Dashboard } from './CoursePages'
import { GlobalHeader } from './GlobalHeader'
import { TopicPage } from './TopicPage'

const Explorer = lazy(() => import('./explorer/Explorer'))
const Hub = lazy(() => import('./collaboration/Hub'))
const Reader = lazy(() => import('./collaboration/Reader'))

export function App() {
  const { pathname } = useLocation()
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  return <>
    <a href="#main-content" className="skip-link">Skip to content</a>
    <GlobalHeader />
    <main id="main-content" tabIndex={-1} className={`frame workspace ${pathname.endsWith('/explorer') ? 'explorer-frame' : ''} ${pathname.includes('/resources/') ? 'reader-frame' : ''}`}>
      <Suspense fallback={<p role="status" className="state-panel">Loading InterLearn…</p>}>
        <Routes>
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/courses" element={<Navigate to="/dashboard" replace />} />
          <Route path="/courses/:courseCode" element={<CoursePage />} />
          <Route path="/courses/:courseCode/explorer" element={<Explorer />} />
          <Route path="/courses/:courseCode/topics/:topicSlug" element={<TopicPage />} />
          <Route path="/courses/:courseCode/topics/:topicSlug/questions" element={<TopicPage view="questions" />} />
          <Route path="/courses/:courseCode/topics/:topicSlug/contributions" element={<TopicPage view="contributions" />} />
          <Route path="/courses/:courseCode/topics/:topicSlug/resources/:associationId" element={<Reader />} />
          <Route path="/explore" element={<Hub mode="explore" />} />
          <Route path="/resources" element={<Hub mode="resources" />} />
          <Route path="/questions" element={<Hub mode="questions" />} />
          <Route path="/contributions" element={<Hub mode="contributions" />} />
          <Route path="/teacher" element={<Hub mode="teacher" />} />
          <Route path="*" element={<div className="state-panel"><h1>Page not found</h1><Link to="/dashboard">Browse courses</Link></div>} />
        </Routes>
      </Suspense>
    </main>
  </>
}
