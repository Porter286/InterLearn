from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models import MAX_TEACHING_WEEK, MIN_TEACHING_WEEK, RelationshipType

TopicSlug = Annotated[str, StringConstraints(min_length=1, max_length=120, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
TeachingWeek = Annotated[int, Field(strict=True, ge=MIN_TEACHING_WEEK, le=MAX_TEACHING_WEEK)]


class CourseSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    title: str
    description: str
    topic_count: int


class TopicSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    slug: str
    title: str
    definition: str
    position: int
    teaching_weeks: list[int]


class CourseDetail(CourseSummary):
    topics: list[TopicSummary]


class TopicConnection(BaseModel):
    relation_type: RelationshipType
    direction: Literal["incoming", "outgoing", "undirected"]
    course_code: str
    topic_slug: str
    topic_title: str
    explanation: str


class TopicDetail(TopicSummary):
    course_code: str
    description: str
    connections: list[TopicConnection]


class GraphTopic(TopicSummary):
    id: int
    course_code: str


class TopicRecord(GraphTopic):
    description: str


class GraphCourse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    title: str


class GraphEdge(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_topic_id: int
    target_topic_id: int
    relation_type: RelationshipType
    explanation: str
    is_example: bool


class CourseGraph(BaseModel):
    course: GraphCourse
    nodes: list[GraphTopic]
    edges: list[GraphEdge]


class Prerequisite(BaseModel):
    topic_id: int
    title: str
    course_code: str
    topic_slug: str
    depth: int
    topic_path: list[int]
    relationship_path: list[int]


class TopicFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    definition: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]
    position: Annotated[int, Field(ge=1, le=2_147_483_647)]


class TopicCreate(TopicFields):
    slug: TopicSlug


class TopicEdit(TopicFields):
    teaching_weeks: Annotated[
        list[TeachingWeek], Field(max_length=MAX_TEACHING_WEEK - MIN_TEACHING_WEEK + 1)
    ] | None = None

    @field_validator("teaching_weeks")
    @classmethod
    def unique_weeks(cls, weeks: list[int] | None) -> list[int] | None:
        return sorted(set(weeks)) if weeks is not None else None


class TopicCreateWithWeeks(TopicEdit):
    slug: TopicSlug


class RelationshipWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_topic_id: Annotated[int, Field(ge=1, le=2_147_483_647)]
    target_topic_id: Annotated[int, Field(ge=1, le=2_147_483_647)]
    relation_type: RelationshipType
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
