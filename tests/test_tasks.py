from scaleapi import ScaleClient
from scaleapi.tasks import TaskReviewStatus


def test_task_review_status_enum():
    assert TaskReviewStatus.Skipped.value == "skipped"
    assert TaskReviewStatus("skipped") == TaskReviewStatus.Skipped
    assert {status.value for status in TaskReviewStatus} == {
        "accepted",
        "fixed",
        "commented",
        "rejected",
        "pending",
        "skipped",
    }


def test_process_tasks_args_single_review_status():
    args = ScaleClient._process_tasks_endpoint_args(
        project_name="test_proj",
        review_status=TaskReviewStatus.Skipped,
    )
    assert args["customer_review_status"] == "skipped"


def test_process_tasks_args_multiple_review_statuses():
    args = ScaleClient._process_tasks_endpoint_args(
        project_name="test_proj",
        review_status=[TaskReviewStatus.Accepted, TaskReviewStatus.Skipped],
    )
    assert args["customer_review_status"] == "accepted,skipped"
