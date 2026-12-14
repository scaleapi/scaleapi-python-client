# pylint: disable=missing-function-docstring
from unittest import mock

import scaleapi
from scaleapi.api import Api
from scaleapi.audits import (
    Audit,
    AuditResult,
    ErrorCategory,
    FeedbackItem,
    FeedbackItemState,
    FeedbackItemType,
    Scope,
    Severity,
    build_fixless_audit_payload,
    build_standard_audit_payload,
)
from scaleapi.tasks import Task

RESPONSE_URL = "https://scaleapi-results.s3.amazonaws.com/annotations.json"
FIX_URL = "https://example.com/fixed_annotations.json"


def test_scope_frames():
    assert Scope.scene(frames=3).as_dict()["interval"] == {
        "type": "frame_range",
        "start": 3,
        "end": 3,
    }
    assert Scope.annotation("a", frames=(0, 9)).as_dict() == {
        "type": "annotation",
        "annotation_id": "a",
        "interval": {"type": "frame_range", "start": 0, "end": 9},
    }


def test_error_item_defaults_and_serialization():
    item = FeedbackItem.error(
        Scope.annotation("cuboid_1", frames=(0, 4), sensor_id=0),
        ErrorCategory.Geometry,
        description="too loose",
    )
    assert item.as_dict() == {
        "type": "error",
        "scope": {
            "type": "annotation",
            "annotation_id": "cuboid_1",
            "sensor_id": 0,
            "interval": {"type": "frame_range", "start": 0, "end": 4},
        },
        "category": "geometry",
        "severity": "standard",
        "description": "too loose",
    }


def test_non_error_items_omit_category_and_severity():
    assert FeedbackItem.comment(Scope.scene(frames=0), "dark").as_dict() == {
        "type": "comment",
        "scope": {
            "type": "scene",
            "interval": {"type": "frame_range", "start": 0, "end": 0},
        },
        "description": "dark",
    }


def test_build_payload_omits_unset_fields():
    assert build_fixless_audit_payload("t1", RESPONSE_URL, accepted=True) == {
        "type": "fixless",
        "result": "accepted",
        "task_id": "t1",
        "target_response_url": RESPONSE_URL,
        "feedback_items": [],
    }
    payload = build_fixless_audit_payload(
        "t1",
        RESPONSE_URL,
        accepted=False,
        feedback_items=[
            FeedbackItem.error(
                Scope.annotation("a", frames=0), ErrorCategory.Label, Severity.Severe
            )
        ],
        comments="see items",
    )
    assert payload["result"] == "rejected"
    assert payload["comments"] == "see items"
    assert payload["feedback_items"][0]["severity"] == "severe"
    assert "metadata" not in payload


def test_client_create_fixless_audit_sends_put():
    client = scaleapi.ScaleClient("test_dummy", "pytest")
    with mock.patch.object(
        client.api, "put_request", return_value={"id": "audit_1", "result": "accepted"}
    ) as put:
        audit = client.create_fixless_audit(
            "t1", RESPONSE_URL, accepted=True, comments="ok"
        )
    put.assert_called_once_with(
        "audits",
        body={
            "type": "fixless",
            "result": "accepted",
            "task_id": "t1",
            "target_response_url": RESPONSE_URL,
            "feedback_items": [],
            "comments": "ok",
        },
    )
    assert audit.id == "audit_1"
    assert audit.result == "accepted"


def _server_item(item, **server_fields):
    """`item` as the API returns it: the sent fields plus Scale's"""
    return {
        **item.as_dict(),
        "id": "fi_1",
        "state": "open",
        "updated_at": "2026-12-09T00:00:00.000Z",
        "updated_by": "user_1",
        "frame_index": 0,
        "error_type": item.type.value,
        **server_fields,
    }


def test_feedback_item_round_trips_from_api():
    sent = [
        FeedbackItem.error(
            Scope.point(
                [412.0, 230.5],
                frames=(4, 6),
                sensor_id=0,
                missing_annotation_class="Pedestrian",
            ),
            ErrorCategory.Missing,
            Severity.Severe,
            description="Pedestrian not labeled",
            metadata={"confidence": 0.8},
        ),
        FeedbackItem.comment(Scope.scene(frames=0, attribute="weather"), "Dark"),
    ]
    for item in sent:
        read = FeedbackItem.from_dict(_server_item(item))
        assert read.as_dict() == item.as_dict()
        assert read.type is item.type
        assert read.category is item.category
        assert read.severity is item.severity
        assert read.scope.type == item.scope.type
        assert read.state is FeedbackItemState.Open
        assert read.id == "fi_1"


def test_feedback_item_grader_output():
    item = FeedbackItem.error(Scope.annotation("a", frames=0), ErrorCategory.Label)
    read = FeedbackItem.from_dict(
        _server_item(
            item,
            grader_output={
                "error_weight": 0,
                "explanation": "annotation not found",
                "conflict": True,
            },
        )
    )
    assert read.grader_output.conflict is True
    assert read.grader_output.explanation == "annotation not found"
    assert FeedbackItem.from_dict(_server_item(item)).grader_output is None


def test_feedback_item_keeps_unknown_values_raw():
    item = FeedbackItem.error(Scope.annotation("a", frames=0), ErrorCategory.Label)
    json = _server_item(item, type="question", category="new", state="archived")
    json["scope"] = {**json["scope"], "new_field": 1}
    read = FeedbackItem.from_dict(json)
    assert read.type == "question"
    assert read.category == "new"
    assert read.state == "archived"
    assert read.as_dict()["type"] == "question"
    assert read.as_dict()["scope"]["new_field"] == 1


def test_audit_feedback_items_are_typed():
    item = FeedbackItem.flag(Scope.scene(frames=(0, 3)), "Check lighting")
    json = {"id": "audit_1", "feedback_items": [_server_item(item)]}
    audit = Audit(json, client=None)
    assert [type(i) for i in audit.feedback_items] == [FeedbackItem]
    assert audit.feedback_items[0].type is FeedbackItemType.Flag
    assert audit.as_dict() is json
    assert Audit({"id": "audit_2"}, client=None).feedback_items == []


def test_client_get_audit():
    client = scaleapi.ScaleClient("test_dummy", "pytest")
    with mock.patch.object(
        client.api, "get_request", return_value={"id": "audit_1", "type": "fixless"}
    ) as get:
        audit = client.get_audit("audit_1")
    get.assert_called_once_with("audit/audit_1")
    assert isinstance(audit, Audit)
    assert audit.id == "audit_1"
    assert audit.type == "fixless"


def test_client_get_task_audits():
    client = scaleapi.ScaleClient("test_dummy", "pytest")
    with mock.patch.object(
        client.api, "get_request", return_value=[{"id": "audit_2"}, {"id": "audit_1"}]
    ) as get:
        audits = client.get_task_audits("t1")
    get.assert_called_once_with("audits/task/t1")
    assert all(isinstance(audit, Audit) for audit in audits)
    assert [audit.id for audit in audits] == ["audit_2", "audit_1"]


def test_client_get_task_audits_empty():
    client = scaleapi.ScaleClient("test_dummy", "pytest")
    with mock.patch.object(client.api, "get_request", return_value=[]):
        assert client.get_task_audits("t1") == []


def test_task_methods_forward_to_client():
    client = mock.Mock()
    task = Task({"task_id": "t1"}, client)
    item = FeedbackItem.comment(Scope.scene(frames=0), "dark")

    task.create_fixless_audit(
        RESPONSE_URL, False, feedback_items=[item], comments="see items"
    )
    client.create_fixless_audit.assert_called_once_with(
        "t1", RESPONSE_URL, False, feedback_items=[item], comments="see items"
    )

    assert task.audits() is client.get_task_audits.return_value
    client.get_task_audits.assert_called_once_with("t1")


def test_api_treats_201_as_success():
    api = Api("test_dummy")
    created = mock.Mock(status_code=201)
    created.json.return_value = {"id": "audit_1"}
    with mock.patch.object(Api, "_http_request", return_value=created):
        assert api.put_request("audits", body={}) == {"id": "audit_1"}


def test_build_standard_payload():
    assert build_standard_audit_payload("t1", RESPONSE_URL, AuditResult.Rejected) == {
        "type": "standard",
        "result": "rejected",
        "task_id": "t1",
        "target_response_url": RESPONSE_URL,
    }
    payload = build_standard_audit_payload(
        "t1",
        RESPONSE_URL,
        AuditResult.Fixed,
        fix_response_url=FIX_URL,
        metadata={"k": "v"},
    )
    assert payload["result"] == "fixed"
    assert payload["fix_response_url"] == FIX_URL
    assert payload["metadata"] == {"k": "v"}
    assert "comments" not in payload


def test_client_create_standard_audit_sends_put():
    client = scaleapi.ScaleClient("test_dummy", "pytest")
    with mock.patch.object(
        client.api, "put_request", return_value={"id": "audit_1", "type": "standard"}
    ) as put:
        audit = client.create_standard_audit(
            "t1", RESPONSE_URL, AuditResult.Fixed, fix_response_url=FIX_URL
        )
    put.assert_called_once_with(
        "audits",
        body={
            "type": "standard",
            "result": "fixed",
            "task_id": "t1",
            "target_response_url": RESPONSE_URL,
            "fix_response_url": FIX_URL,
        },
    )
    assert audit.id == "audit_1"
    assert audit.type == "standard"


def test_task_create_standard_audit_forwards_to_client():
    client = mock.Mock()
    task = Task({"task_id": "t1"}, client)
    task.create_standard_audit(RESPONSE_URL, AuditResult.Accepted, comments="ok")
    client.create_standard_audit.assert_called_once_with(
        "t1", RESPONSE_URL, AuditResult.Accepted, comments="ok"
    )
