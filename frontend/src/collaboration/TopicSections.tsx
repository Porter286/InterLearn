import type { TopicDetail } from '../api'
import { Discussion } from './Discussion'
import { TopicContributions } from './Proposals'
import { ResourceList } from './ResourceForms'
import { PrivatePanel } from './Shared'
import { topicContext } from './types'

export default function TopicLearning({ topic, view }: {
  topic: TopicDetail; view: 'resources' | 'questions' | 'contributions'
}) {
  const context = topicContext(topic)
  return <PrivatePanel course={context.code}>
    {session => {
      const canTeach = session.teacher_courses.includes(context.code)
      if (view === 'resources') return <ResourceList context={context} canTeach={canTeach} />
      if (view === 'questions') return <Discussion key={context.slug} context={context} canTeach={canTeach} />
      return <TopicContributions key={context.slug} context={context} session={session} />
    }}
  </PrivatePanel>
}
