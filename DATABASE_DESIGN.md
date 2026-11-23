# InterLearn Database Design

## Design objectives

The database supports a course-owned knowledge network, contextual collaboration and recorded review decisions. Its main workload is online transaction processing. The design must preserve course ownership, reject invalid graph relationships and keep a discussion tied to the resource version that a learner consulted.

The verified PostgreSQL 17.12 deployment uses Alembic head `0008_retire_material_imports` and has **22 public base tables**, comprising 21 application or supporting tables and `alembic_version`. Automatic lecture import tables and the source-reference compatibility layer were retired. The schema history retains the revisions that originally introduced them. [Current migration](backend/migrations/versions/0008_retire_material_imports.py)

## Core entities and cardinalities

| Area | Tables and responsibilities |
| --- | --- |
| Identity and courses | `users` and `courses` are linked many-to-many through `course_memberships`. A membership gives one user one role for one course. |
| Knowledge network | `course_topics` belongs to `courses`. `topic_teaching_weeks` stores zero or more week assignments per topic. `topic_relationships` connects pairs of topics with typed relationships. `relationship_cycle_guards` provides a write-serialisation row for each directed relationship type. `topic_versions` records successive topic revisions. |
| Governance | `knowledge_proposals` records proposed changes. `proposal_scopes` identifies each course whose decision is required. `proposal_reviews` records a decision for that scope. `audit_events` records significant operations and their provenance. |
| Learning resources | `learning_resources` is a course-owned resource identity. `resource_versions` records its versions. `topic_resources` is the many-to-many recommendation between topics and resources in the same course. It selects one recommended version of the resource. |
| Discussion and feedback | `questions` belongs to a topic and can also refer to a recommendation, version and anchor. `content_anchors` stores version-bound locations. `annotations` attaches a post to an anchor. `answers` belongs to a question, and `answer_verifications` records verification of a specific answer revision. `resource_feedback` stores a member's feedback for one recommendation. |
| Migration tracking | `alembic_version` records the applied schema revision. |

Integer identity keys identify most entities. Alternate keys such as `courses.code`, `users.email` and `(course_id, slug)` on `course_topics` give stable lookup and uniqueness rules. An expression index also prevents duplicate titles in the same course after case and whitespace normalisation. Course topic slugs remain stable through the edit API. [Knowledge models](backend/app/models.py) · [Collaboration models](backend/app/collaboration_models.py)

## Composite keys and referential integrity

Composite keys express identity where it depends on several fields. For example, `(user_id, course_id)` identifies membership, `(topic_id, week)` identifies a teaching-week assignment, `(topic_id, version)` identifies a topic revision, and `(association_id, user_id)` identifies one feedback record. The composite primary key `(proposal_id, course_id)` identifies both an approval scope and its review. The review's composite foreign key requires an existing scope for the same proposal/course pair.

Some tables use both a surrogate primary key and a wider unique key. The wider key lets a composite foreign key check contextual fields together. A foreign key to an ID alone would accept a valid row from the wrong context.

| Referencing fields | Referenced fields | Integrity rule |
| --- | --- | --- |
| `topic_resources(topic_id, course_id)` | `course_topics(id, course_id)` | The recommendation's topic belongs to its course. |
| `topic_resources(resource_id, course_id)` | `learning_resources(id, course_id)` | The recommended resource belongs to the same course. |
| `topic_resources(recommended_version_id, resource_id)` | `resource_versions(id, resource_id)` | The selected version belongs to the recommended resource. |
| `content_anchors(association_id, resource_id)` and `content_anchors(version_id, resource_id)` | `topic_resources(id, resource_id)` and `resource_versions(id, resource_id)` | The location's recommendation and version refer to the same resource. |
| `questions(association_id, topic_id, resource_id)` and `questions(version_id, resource_id)` | `topic_resources(id, topic_id, resource_id)` and `resource_versions(id, resource_id)` | A resource question stays within its topic's recommendation and the selected resource. |
| `questions(anchor_id, association_id, version_id)` | `content_anchors(id, association_id, version_id)` | If the question has a location, its anchor matches the same recommendation and exact version. |

A CHECK constraint allows a standalone topic question with no resource context or a resource question with the association, resource and version specified. An anchor is optional in the latter case. Database constraints enforce relationships between rows. The FastAPI service enforces who can perform an operation using current course membership. [Context constraints](backend/app/collaboration_models.py) · [Authorisation checks](backend/app/auth.py)

## Normalisation decisions

Independent facts are stored at their own level. A course is separate from its membership rows, a resource from its versions, and a proposal from its required courses and decisions. Teaching weeks use one row per topic/week pair. This makes membership and week uniqueness enforceable and allows filtering directly from relational data. Week 0 is an explicit assignment. An unassigned topic has no matching week rows. [Week range migration](backend/migrations/versions/0005_allow_week_zero.py)

Certain contextual keys are repeated deliberately. For example, a recommendation stores `course_id` alongside its topic and resource IDs so PostgreSQL can enforce same-course ownership with composite foreign keys. A version's metadata is immutable so historical references remain meaningful. Proposal payloads, dependency snapshots and audit details use JSONB for records whose contents vary by operation. Core membership, relationship, scope and resource references are represented as relational columns and keys. Proposal snapshots are checked by the service at review time. [Proposal implementation](backend/app/governance.py)

## Directed and symmetric knowledge relationships

| Relationship | Meaning and storage |
| --- | --- |
| `PREREQUISITE_OF` | Directed from the required topic to the topic that depends on it. |
| `PART_OF` | Directed from a component topic to the topic it forms part of. |
| `RELATED_TO` | Symmetric. The endpoints are stored in increasing ID order, and either endpoint can be used to find the relationship. |

Endpoint foreign keys require existing topics. A CHECK prevents self-relationships and enforces canonical ordering for `RELATED_TO`. A unique key on the two endpoints and relationship type prevents duplicate rows and, with canonical ordering, symmetric duplicates. Directed relationships of different types can describe the same pair. The graph query selects the active topics of one course and their incident edges, adding the directly connected external topics needed to render those edges. [Relationship model](backend/app/models.py) · [Graph query](backend/app/knowledge_queries.py)

## Recursive graph traversal

The prerequisite API uses a recursive common table expression (CTE). The first step finds `PREREQUISITE_OF` edges whose target is the selected topic. Subsequent steps follow incoming edges from the current prerequisite. Each result carries the depth, topic ID path and relationship ID path. This preserves alternative paths to the same prerequisite and works across course boundaries. The query excludes repeated topics within the current path and uses a depth limit. The API defaults to six levels and accepts values from 1 to 12. [Recursive CTE](backend/app/knowledge_queries.py) · [API depth validation](backend/app/knowledge.py)

## Trigger-enforced cycle prevention

On inserting or changing the endpoints or type of a directed edge, an `AFTER` trigger checks reachability from the edge's target. If the source is reachable along edges of the same type, the edge closes a cycle and PostgreSQL rejects the statement. `PREREQUISITE_OF` and `PART_OF` are checked separately.

Before reading the graph, the trigger updates a guard row for the directed type. Concurrent writers of that type therefore cannot both make a decision using stale graph state. Under stronger isolation, a competing stale transaction can receive a serialization failure and must retry. This protection applies when relationships are written through the direct editing or proposal publication paths. [PL/pgSQL trigger](backend/migrations/versions/0002_knowledge_network.py) · [Concurrency tests](backend/tests/test_cycle_concurrency.py)

## Cross-course review and transactional publication

A proposal names its originating course and records the official revisions it depends on. A relationship proposal derives its required scopes from the courses of its endpoints. A course teacher who submits a cross-course proposal records the originating course's approval during submission. Publication requires a distinct approval record for **each affected course scope**. A teacher authorised for both courses can record both decisions.

The review service verifies the reviewer's current course role and locks the proposal row. It recognises an identical repeated decision and rejects a conflicting second decision for the same scope. The service locks affected official records, checks their current revisions against the proposal snapshot, and marks outdated proposals stale. A nested `NOT EXISTS` query checks that there is no required scope lacking an approval.

The final approval, official mutation, outcome and publication audit events share a transaction. If the final mutation violates a relationship constraint or another integrity rule, the transaction rolls back that approval and publication. Previously committed decisions remain. Authorisation and completeness are enforced by the application transaction, while keys and graph constraints also apply to direct SQL writes. [Review transaction](backend/app/governance.py) · [Approval SQL](backend/app/governance_queries.py) · [Governance tests](backend/tests/test_governance.py)

## Topic revision history and deletion

Triggers initialise and advance a topic's revision and append a row to `topic_versions` when its topic row changes. Each revision records the title, definition, description, position and timestamp, with an editor and originating proposal where applicable. Audit records capture significant changes, and normal updates or deletes of protected history rows are rejected by database triggers. Changing only teaching-week rows does not advance the topic revision or create a historical week snapshot.

Topic removal is a soft delete. The service rejects removal while the topic has edges, recommendations, active questions or relevant pending proposals. It records removal in the audit log and excludes the topic from normal reads. This preserves its identities and historical references. [History triggers](backend/migrations/versions/0003_collaborative_learning_add_collaborative_learning_and_.py) · [Topic removal](backend/app/knowledge.py)

## Resource versioning and anchored discussions

A resource has a stable course-owned identity and a unique version number within that resource. A new version gets a new row. An external version records a URL and metadata. A hosted PDF version records a storage key, SHA-256 digest, byte size, MIME type and page count. The file is kept on disk so a restorable deployment needs both database data and the matching file directory.

An anchor records a one-based PDF page, optionally with selected text and a rectangle, or a non-negative video timestamp in milliseconds. Database checks separate the anchor shapes. The service verifies that a PDF page is within the hosted version and checks a video timestamp against its recorded duration when available. Changing a recommendation to a newer version leaves historical questions and annotations attached to their original version. A teacher's answer verification is similarly tied to one answer revision through `(answer_id, revision)`. Editing the answer invalidates the current verification indicator until that revision is verified. [Resources](backend/app/resources.py) · [Discussions and anchors](backend/app/discussions.py)

The insights queries aggregate unanswered questions, verified-answer coverage, feedback and anchored discussion activity. They give a teacher an overview of activity in a course. [Insights queries](backend/app/insights.py)

## Design limitations

- **Direct edits use last-writer-wins.** The update endpoint locks the topic row but does not require a revision from the editor. A stale form may overwrite a more recent change.
- **History has a defined scope.** Topic snapshots omit week-only changes. Answer verification records preserve the decision and revision number, but the database does not store a separate immutable copy of every answer text.
- **Application authorisation requires trusted database access.** Course roles and approval completeness are checked by FastAPI. The development database account is a superuser and exceeds runtime needs. Database-owner or administrator access can bypass application controls.
- **File storage has a separate recovery boundary.** Referential integrity covers stored metadata and database links. Hosted files require their own backup and access controls, and external URLs can change independently of the database.
- **Cycle checks trade write concurrency for integrity.** Guard rows serialise relationship writes by directed type, including changes in otherwise unrelated courses. The graph and discussion queries have been validated for the local demonstration workload.
