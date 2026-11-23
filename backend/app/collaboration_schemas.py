from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator, model_validator

from app.schemas import RelationshipWrite, TopicCreate

Id = Annotated[int, Field(ge=1, le=2_147_483_647)]
Rating = Annotated[int, Field(ge=1, le=5)]
Milliseconds = Annotated[int, Field(ge=0, le=2_147_483_647)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
RecommendationRationale = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]
ResourceKind = Literal["PDF", "VIDEO", "CODE", "WEBSITE", "OTHER"]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExternalVersion(StrictInput):
    source_url: HttpUrl
    media_type: Literal["text/html", "video/mp4", "video/webm", "application/pdf"] = "text/html"
    duration_ms: Milliseconds | None = None


class ExternalResource(ExternalVersion):
    title: Title
    kind: ResourceKind


class Recommendation(StrictInput):
    rationale: RecommendationRationale | None = None
    learning_order: Id = 1
    difficulty: Rating | None = None

    @field_validator("rationale")
    @classmethod
    def empty_rationale(cls, value: str | None) -> str | None:
        return value or None


class RecommendResource(Recommendation):
    resource_id: Id | None = None
    external: ExternalResource | None = None

    @model_validator(mode="after")
    def one_resource(self):
        if (self.resource_id is None) == (self.external is None):
            raise ValueError("Choose one existing resource or supply an external resource.")
        return self


class RecommendVersion(StrictInput):
    version_id: Id


class TopicSuggestion(StrictInput):
    topic_id: Id
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] | None = None
    definition: Reason | None = None
    description: Body | None = None

    @model_validator(mode="after")
    def changed_content(self):
        if not any((self.title, self.definition, self.description)):
            raise ValueError("Supply at least one proposed content change.")
        return self


class RelationshipSuggestion(RelationshipWrite):
    relationship_id: Id


class ResourceSuggestion(RecommendResource):
    topic_id: Id


class ProposalInput(StrictInput):
    rationale: Reason


class CreateTopicProposal(ProposalInput):
    kind: Literal["CREATE_TOPIC"]
    change: TopicCreate


class UpdateTopicProposal(ProposalInput):
    kind: Literal["UPDATE_TOPIC"]
    change: TopicSuggestion


class CreateRelationshipProposal(ProposalInput):
    kind: Literal["CREATE_RELATIONSHIP"]
    change: RelationshipWrite


class UpdateRelationshipProposal(ProposalInput):
    kind: Literal["UPDATE_RELATIONSHIP"]
    change: RelationshipSuggestion


class ResourceProposal(ProposalInput):
    kind: Literal["RESOURCE_RECOMMENDATION"]
    change: ResourceSuggestion


ProposalCreate = Annotated[
    CreateTopicProposal | UpdateTopicProposal | CreateRelationshipProposal | UpdateRelationshipProposal | ResourceProposal,
    Field(discriminator="kind"),
]


class ReviewInput(StrictInput):
    decision: Literal["APPROVED", "REJECTED"]
    comment: Reason


class PdfRect(StrictInput):
    x: Annotated[float, Field(ge=0, le=1)]
    y: Annotated[float, Field(ge=0, le=1)]
    width: Annotated[float, Field(gt=0, le=1)]
    height: Annotated[float, Field(gt=0, le=1)]

    @model_validator(mode="after")
    def inside_page(self):
        if self.x + self.width > 1.000001 or self.y + self.height > 1.000001:
            raise ValueError("Selection must be inside the page.")
        return self


class PdfAnchorInput(StrictInput):
    kind: Literal["PDF"]
    page: Id
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None = None
    rect: PdfRect | None = None


class VideoAnchorInput(StrictInput):
    kind: Literal["VIDEO"]
    timestamp_ms: Milliseconds


AnchorInput = Annotated[PdfAnchorInput | VideoAnchorInput, Field(discriminator="kind")]


class ResourceContext(StrictInput):
    association_id: Id
    version_id: Id
    anchor: AnchorInput | None = None


class QuestionFields(StrictInput):
    title: Title
    body: Body


class QuestionCreate(QuestionFields):
    resource: ResourceContext | None = None


class TextPost(StrictInput):
    body: Body


class AnnotationInput(TextPost):
    anchor: PdfAnchorInput


class FeedbackInput(StrictInput):
    helpfulness: Rating
    difficulty: Rating
    needs_clarification: bool = False
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ""
