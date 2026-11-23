# InterLearn Project Specification

## Purpose and scope

InterLearn is a web prototype for SOE206TC Database Development and Design Coursework 1 at Xi'an Jiaotong-Liverpool University. The project starts from a design problem in a course-based learning environment. A student may find a lecture, practical example or discussion under a course without being able to trace how it relates to a specific topic, earlier knowledge or a concept taught elsewhere. InterLearn gives these connections explicit structure and makes a discussion referable to the same resource location for every participant.

The prototype uses demonstration data, local accounts and a standalone PostgreSQL database. It explores how topic-level navigation and course-governed contributions could complement the Learning Mall Core context.

## Users and design objectives

| User | Needs addressed by the prototype |
| --- | --- |
| Student | Find a topic within a course, follow prerequisite and cross-course links, read resources in context, discuss a specific location, and track a proposed change through review. |
| Teacher | Maintain the official topics and resources for an assigned course, review proposed changes, verify individual answers, and identify unanswered questions or difficult resources. |
| Public visitor | Browse the course catalogue, topic descriptions and official knowledge graph without accessing private learning resources or discussions. |

The design has three objectives.

- **Cross-course discovery.** Keep course-specific context while allowing explicit relationships between related topics across courses.
- **Location-specific discussion.** Keep a reference to the particular resource version and location that a question or annotation concerns.
- **Accountable revision.** Allow learners to contribute while giving the relevant course scopes responsibility for what enters the official graph.

## Course-First Architecture

A `CourseTopic` has one owning course. For example, **SQL JOIN** belongs to SOE206TC and **Data Preprocessing** belongs to AIP202TC. An explicit relationship between them supports navigation while allowing each course to choose its own definition, sequencing and learning resources. The course code and topic slug identify the topic in the interface.

A course-owned model reduces the coordination needed to add or revise course material. A shared global concept model could unify terminology across courses, but would require additional decisions about identity, ownership and which course-specific meanings to preserve. InterLearn handles shared meaning at the relationship level. PostgreSQL stores the graph as rows, and the web client draws those rows as a network. [Database design](DATABASE_DESIGN.md)

## Implemented functions

| Area | Behaviour |
| --- | --- |
| Courses and topics | Browse courses and topic detail pages. A course teacher can add, edit or remove topics subject to dependency checks. Multiple teaching weeks from 0 to 53 can be assigned, displayed and filtered. |
| Knowledge Explorer | Inspect nodes, relationship types and directions, traverse connected courses and explore prerequisite paths. |
| Learning resources | Link existing course resources to topics, upload hosted PDFs or recommend external materials. Recommendations carry a selected version, an optional rationale and teaching metadata. |
| Discussion and feedback | Members post topic questions and answers. They can ask about a resource version, anchor questions to hosted PDF pages or direct video timestamps, annotate hosted PDFs and rate recommended resources. |
| Contributions | Propose a new topic or relationship, revise a topic or relationship, or recommend a resource. Inspect approval scopes, decisions and publication outcomes. |
| Revision and provenance | View topic history and immutable resource versions. The Teacher Workspace exposes review history, audit events and discussion and feedback aggregates. |

Teaching weeks are maintained by teachers. The automatic lecture extraction experiment is retired.

## Course-scoped authorisation

Roles are stored on `CourseMembership`. A user can teach one course and be a student in another. The API checks membership or teacher status in the relevant course on protected operations.

- Public access covers the course catalogue and official topic and graph metadata.
- Members can read their courses' resources, discussions and topic history, and can post questions, answers, annotations and feedback. Community posts can be published directly. Authors may edit or remove their own questions or answers.
- Course teachers can manage their courses' official topics, internal relationships and resource recommendations. They can verify answers and record review decisions for scopes they teach.
- Students can propose changes and see their status. They cannot write to the official knowledge network directly. Proposals are visible to their submitters and to teachers of the required scopes.

## Relationship and review rules

`PREREQUISITE_OF` points from prerequisite to dependent topic. `PART_OF` points from component to whole. `RELATED_TO` is symmetric. Self-relationships and duplicate relationships are invalid. The two directed types are checked for cycles independently.

A proposal that affects a single course requires that course's approval. A cross-course relationship proposal requires **approval from both affected course scopes**. If the submitter teaches the originating course, submission records that course's approval. An account authorised to teach both courses may act for both, with a separate review record for each scope. Direct teacher relationship endpoints allow only course-internal changes. The preloaded cross-course example has a read-only example flag.

A proposal can be pending, partially approved, approved, rejected or stale. Version checks detect changes to affected official records before publication. A rejection closes the proposal without applying the proposed change. The final approval, official mutation, outcome and publication audit events are committed in one transaction. [Review service](backend/app/governance.py) · [Review and revision queries](backend/app/governance_queries.py)

## Resource and discussion rules

Learning resources belong to a course and can be recommended for several of its topics. Each recommendation points to an existing version of that resource. Questions always belong to a topic, may reference a resource version, and may have an anchor in that version. Publishing a new PDF version or changing the recommended version preserves existing discussion references.

PDF selection is available within the hosted reader when a text layer is present. Page-level anchors also support PDFs without selectable text. Video anchors use timestamps in supported direct media files. A URL to an external website or video page is a reference, and its continuing availability is outside InterLearn's control.

Teachers verify answers by revision. Editing an answer changes its revision, so an earlier verification does not verify the edited answer. Learning insights summarise discussion and resource feedback activity. These counts describe usage and coverage.

## Implementation and verification boundaries

The implementation consists of React and TypeScript, FastAPI and Pydantic, SQLAlchemy, PostgreSQL and Alembic. It is an online transaction processing system. SQLAlchemy handles ordinary entity operations, while parameterised SQL handles graph discovery, recursive prerequisite traversal, approval completeness and teacher aggregates. Consistency relies on PostgreSQL keys, constraints and triggers as well as application authorisation and transaction boundaries. [Database design](DATABASE_DESIGN.md)

Verification focuses on duplicate and cyclic edges, concurrent review, attempts to bypass course permissions, stale proposals, rollback of failed publication and preservation of resource anchors after version changes. The repository's [README](README.md) records the reproducible setup, test evidence and limitations of the current prototype.

The verified scope is a local prototype. Production identity and deployment hardening remain outside this scope. The H3 package contains the demonstration snapshot and restoration procedure. Phase reports, interface changes and the retired import workflow remain historical development records.
