from io import BytesIO

import pytest
from pypdf import PdfWriter
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.resources import PDF_LIMIT

TOPIC = "/api/courses/SOE206TC/topics/sql-join"
OTHER_TOPIC = "/api/courses/SOE206TC/topics/normalisation"
PRIVATE_TOPIC = "/api/courses/AIP202TC/topics/data-preprocessing"


def pdf_bytes(pages=2):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


def upload(client, content, path=TOPIC + "/resources/pdf", *, mime="application/pdf"):
    return client.post(path, data={"title": "Join handout", "rationale": "Read before the join lab.",
                                  "learning_order": "2", "difficulty": "3"},
                       files={"file": ("../../unsafe-name.pdf", content, mime)})


def external(client, **resource):
    return client.post(TOPIC + "/resources", json={"rationale": "Useful reference.", "external": resource})


def question(client, **kwargs):
    return client.post(TOPIC + "/questions", json={"title": "How does this work?",
                                                   "body": "I need a worked explanation.", **kwargs})


@pytest.fixture
def upload_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERLEARN_FILE_STORAGE", str(tmp_path))
    return tmp_path


def test_resource_reuse_and_pdf_download_access(client, account, upload_directory):
    assert upload(client, pdf_bytes()).status_code == 401
    account("maya")
    assert upload(client, pdf_bytes()).status_code == 403
    assert external(client, title="Site", source_url="https://example.org", kind="WEBSITE").status_code == 403
    account("lin")
    content = pdf_bytes()
    response = upload(client, content)
    assert response.status_code == 201, response.text
    resource = response.json()
    assert (resource["learning_order"], resource["difficulty"]) == (2, 3)
    duplicate = client.post(OTHER_TOPIC + "/resources", json={
        "resource_id": resource["resource_id"], "rationale": "A second topic reuses the material.",
    })
    assert duplicate.status_code == 201
    assert duplicate.json()["resource_id"] == resource["resource_id"]
    assert client.post(OTHER_TOPIC + "/resources", json={
        "resource_id": resource["resource_id"], "rationale": "Duplicate",
    }).status_code == 409
    identifier = resource["id"]
    version = resource["recommended_version"]["id"]
    file = f"/resources/{identifier}/versions/{version}/file"
    assert resource["recommended_version"]["page_count"] == 2
    assert len(resource["recommended_version"]["sha256"]) == 64
    stored, = upload_directory.iterdir()
    assert stored.name != "unsafe-name.pdf" and stored.suffix == ".pdf"
    assert stored.read_bytes() == content
    account("maya")
    assert client.get(TOPIC + file).content == content
    account("chen")
    assert client.get(TOPIC + "/resources").status_code == 403
    assert client.get(TOPIC + file).status_code == 403
    assert client.get(PRIVATE_TOPIC + file).status_code == 404
    assert client.get(TOPIC + "/questions").status_code == 403
    assert client.get(TOPIC + f"/resources/{identifier}/versions/{version}/annotations").status_code == 403


@pytest.mark.parametrize(("kind", "expected"), [
    ("wrong-mime", 415), ("no-pdf-signature", 422), ("malformed-pdf", 422), ("too-large", 413),
])
def test_invalid_uploads_leave_no_files_or_resource_rows(client, account, upload_directory, kind, expected):
    account("lin")
    content = {"wrong-mime": pdf_bytes(1), "no-pdf-signature": b"Not a PDF",
               "malformed-pdf": b"%PDF-missing-body",
               "too-large": PDF_LIMIT + 1}[kind]
    if isinstance(content, int):
        content = b"%PDF-" + b"x" * (content - 5)
    response = upload(client, content, mime="text/plain" if kind == "wrong-mime" else "application/pdf")
    assert response.status_code == expected
    assert not list(upload_directory.iterdir())
    assert client.get(TOPIC + "/resources").json() == []


def test_failed_version_write_compensates_after_staging(client, account, upload_directory):
    account("lin")
    resource = external(client, title="Code sample", source_url="https://example.org/code", kind="CODE").json()
    path = TOPIC + f"/resources/{resource['id']}"
    assert upload(client, pdf_bytes(), path + "/versions/pdf").status_code == 422
    assert not list(upload_directory.iterdir())
    assert len(client.get(path).json()["versions"]) == 1


def test_pdf_annotations_and_questions_stay_on_immutable_historical_versions(client, account, upload_directory, db):
    account("lin")
    original = pdf_bytes()
    resource = upload(client, original).json()
    association = resource["id"]
    version = resource["recommended_version"]["id"]
    path = TOPIC + f"/resources/{association}"
    version_path = path + f"/versions/{version}"
    account("maya")
    context = {"association_id": association, "version_id": version,
               "anchor": {"kind": "PDF", "page": 2, "quote": "Join condition",
                          "rect": {"x": .1, "y": .2, "width": .3, "height": .04}}}
    posted = question(client, resource=context)
    assert posted.status_code == 201
    anchored = posted.json()["anchor"]
    assert anchored["page"] == 2 and anchored["quote"] == "Join condition"
    assert question(client, resource={**context, "anchor": {"kind": "PDF", "page": 3}}).status_code == 422
    annotation = client.post(version_path + "/annotations", json={"body": "Read this line.", "anchor": context["anchor"]})
    assert annotation.status_code == 201
    assert client.get(version_path + "/annotations?page=2").json()[0]["anchor"]["version_id"] == version
    assert len(client.get(version_path + "/anchors").json()) == 2
    account("lin")
    new = upload(client, pdf_bytes(1), path + "/versions/pdf")
    assert new.status_code == 201, new.text
    fresh = new.json()
    assert fresh["version"] == 2 and fresh["id"] != version
    assert client.get(path).json()["recommended_version"]["id"] == fresh["id"]
    assert client.get(version_path + "/file").content == original
    history = client.get(TOPIC + "/questions", params={"association_id": association, "version_id": version}).json()
    assert history[0]["anchor"] == anchored
    assert client.get(TOPIC + "/questions", params={"association_id": association, "version_id": fresh["id"]}).json() == []
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            db.execute(text("UPDATE resource_versions SET page_count = 5 WHERE id = :id"), {"id": version})
    assert client.get(path).json()["versions"][1]["page_count"] == 2


def test_video_timestamp_validation_and_filters(client, account):
    account("lin")
    video = external(client, title="Join walkthrough", source_url="https://example.org/join.mp4",
                     kind="VIDEO", media_type="video/mp4", duration_ms=45000).json()
    association, version = video["id"], video["recommended_version"]["id"]
    account("maya")
    resource = {"association_id": association, "version_id": version}
    for timestamp in (-1, 45001):
        assert question(client, resource={**resource, "anchor": {"kind": "VIDEO", "timestamp_ms": timestamp}}).status_code == 422
    response = question(client, resource={**resource, "anchor": {"kind": "VIDEO", "timestamp_ms": 32700}})
    assert response.status_code == 201, response.text
    assert client.get(TOPIC + f"/questions/{response.json()['id']}").json()["anchor"]["timestamp_ms"] == 32700
    assert client.get(TOPIC + f"/resources/{association}/versions/{version}/anchors").json()[0]["version_id"] == version
    account("lin")
    hotspot, = client.get("/api/courses/SOE206TC/insights").json()["anchors"]
    assert (hotspot["start_ms"], hotspot["end_ms"]) == (30000, 45000)


def test_course_discussions_edit_soft_delete_and_teacher_verification(client, account):
    account("maya")
    created = question(client)
    assert created.status_code == 201
    question_url = TOPIC + f"/questions/{created.json()['id']}"
    assert client.put(question_url, json={"title": "Edited title", "body": "Clarified question."}).status_code == 200
    account("alex")
    assert client.get(question_url).json()["title"] == "Edited title"
    answer = client.post(question_url + "/answers", json={"body": "Use a join predicate."})
    assert answer.status_code == 201
    answer_url = question_url + f"/answers/{answer.json()['id']}"
    assert client.delete(question_url).status_code == 403
    assert client.post(answer_url + "/verify").status_code == 403
    account("chen")
    assert client.post(answer_url + "/verify").status_code == 403
    account("lin")
    first = client.post(answer_url + "/verify")
    assert first.status_code == 200
    assert client.post(answer_url + "/verify").json() == first.json()
    assert client.get(question_url).json()["answers"][0]["verification"]["teacher"] == "Dr. Lin"
    account("alex")
    assert client.put(answer_url, json={"body": "Clarify NULL behavior."}).status_code == 200
    assert client.get(question_url).json()["answers"][0]["verification"] is None
    assert client.delete(answer_url).status_code == 204
    assert client.get(question_url).json()["answers"] == []
    account("maya")
    assert client.delete(question_url).status_code == 204
    assert client.get(question_url).status_code == 404
    assert client.get(TOPIC + "/questions").json() == []


def test_feedback_upserts_once_and_teacher_insights_use_live_aggregates(client, account):
    account("lin")
    resource = external(client, title="Code guide", source_url="https://example.org/code", kind="CODE").json()
    path = TOPIC + f"/resources/{resource['id']}/feedback"
    account("maya")
    data = dict(helpfulness=3, difficulty=4, needs_clarification=True, comment="A tricky example.")
    assert client.get(path).json() is None
    assert client.put(path, json=data).status_code == 200
    assert client.put(path, json={**data, "difficulty": 9}).status_code == 422
    assert client.put(path, json={**data, "difficulty": 5}).status_code == 200
    assert client.get(path).json()["difficulty"] == 5
    assert question(client).status_code == 201
    assert client.get("/api/courses/SOE206TC/insights").status_code == 403
    account("lin")
    report = client.get("/api/courses/SOE206TC/insights")
    assert report.status_code == 200, report.text
    records = report.json()
    assert records["discussion"][0]["unanswered"] == 1
    feedback, = records["resources"]
    assert (feedback["ratings"], feedback["difficulty"], feedback["clarification"]) == (1, 5, 1)
