from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from quart import Quart

import app as application_module
from mongo_table_connecters import evidence_matrix_jobs


class _Result:
    def __init__(self, modified_count: int = 0):
        self.modified_count = modified_count


class _Cursor(list):
    def sort(self, key, direction):
        return _Cursor(sorted(self, key=lambda item: item.get(key), reverse=direction < 0))

    def limit(self, value):
        return _Cursor(self[:value])


class _Collection:
    def __init__(self):
        self.documents: dict[str, dict] = {}

    def create_index(self, *_args, **_kwargs):
        return None

    @classmethod
    def _matches(cls, document, query):
        for key, expected in query.items():
            if key == "$or":
                if not any(cls._matches(document, item) for item in expected):
                    return False
                continue
            actual = document.get(key)
            if isinstance(expected, dict):
                for operator, value in expected.items():
                    if operator == "$in" and actual not in value:
                        return False
                    if operator == "$lte" and not (actual is not None and actual <= value):
                        return False
                    if operator == "$lt" and not (actual is not None and actual < value):
                        return False
                    if operator == "$gt" and not (actual is not None and actual > value):
                        return False
            elif actual != expected:
                return False
        return True

    def insert_one(self, document):
        self.documents[document["_id"]] = deepcopy(document)
        return _Result()

    def find_one(self, query):
        document = self._matching_document(query)
        return deepcopy(document) if document else None

    def find(self, query):
        return _Cursor(
            deepcopy(document)
            for document in self.documents.values()
            if self._matches(document, query)
        )

    def update_one(self, query, update):
        document = self._matching_document(query)
        if document is None:
            return _Result()
        self._apply_update(document, update)
        return _Result(1)

    def find_one_and_update(self, query, update, *, return_document=None):
        document = self._matching_document(query)
        if document is None:
            return None
        self._apply_update(document, update)
        return deepcopy(document)

    def _matching_document(self, query):
        return next(
            (document for document in self.documents.values() if self._matches(document, query)),
            None,
        )

    @staticmethod
    def _apply_update(document, update):
        document.update(deepcopy(update.get("$set") or {}))
        for key, value in (update.get("$inc") or {}).items():
            document[key] = int(document.get(key) or 0) + int(value)


@pytest.fixture
def jobs(monkeypatch):
    collection = _Collection()
    monkeypatch.setattr(evidence_matrix_jobs, "collection", collection)
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))
    return collection


def _create():
    return evidence_matrix_jobs.create_evidence_matrix_job(
        owner_id="user-1",
        mode="chat",
        conversation_id="conversation-1",
        request_payload={"messages": [{"role": "user", "content": "private requirement"}]},
        auth_claims={"oid": "user-1", "groups": ["private-group"]},
    )


def test_job_encrypts_request_claims_and_result_at_rest(jobs):
    job = _create()
    stored = jobs.documents[job["_id"]]

    assert "private requirement" not in str(stored)
    assert "private-group" not in str(stored)
    request_payload, claims = evidence_matrix_jobs.decrypt_evidence_matrix_job_input(stored)
    assert request_payload["messages"][0]["content"] == "private requirement"
    assert claims["groups"] == ["private-group"]

    claimed = evidence_matrix_jobs.claim_evidence_matrix_job(job["_id"], "worker-1")
    assert claimed and claimed["progress_percent"] == 10
    assert evidence_matrix_jobs.update_evidence_matrix_job_progress(
        job["_id"], "worker-1", stage="evaluating", progress_percent=35
    )
    completed = evidence_matrix_jobs.complete_evidence_matrix_job(
        job["_id"], "worker-1", result={"message": {"content": "private result"}}
    )

    assert completed and completed["status"] == "succeeded"
    assert "private result" not in str(jobs.documents[job["_id"]])
    assert evidence_matrix_jobs.serialize_evidence_matrix_job(completed)["result"] == {
        "message": {"content": "private result"}
    }


def test_owner_acl_retry_limit_and_safe_error(jobs):
    job = _create()
    assert evidence_matrix_jobs.get_evidence_matrix_job(job["_id"], owner_id="other") is None
    evidence_matrix_jobs.claim_evidence_matrix_job(job["_id"], "worker-1")
    failed = evidence_matrix_jobs.complete_evidence_matrix_job(
        job["_id"], "worker-1", error="provider token=secret failed"
    )

    assert failed and failed["error"] == {
        "code": "EvaluationError",
        "message": "Evidence Matrix evaluation failed",
    }
    assert evidence_matrix_jobs.retry_evidence_matrix_job(job["_id"], "other") is None
    retried = evidence_matrix_jobs.retry_evidence_matrix_job(job["_id"], "user-1")
    assert retried and retried["status"] == "queued"


def test_expired_lease_is_recoverable(jobs):
    job = _create()
    jobs.documents[job["_id"]].update(
        {
            "status": "running",
            "worker_id": "dead-worker",
            "lease_expires_at": datetime.now(timezone.utc) - timedelta(seconds=1),
        }
    )

    recoverable = evidence_matrix_jobs.list_recoverable_evidence_matrix_jobs()

    assert [item["_id"] for item in recoverable] == [job["_id"]]


@pytest.mark.asyncio
async def test_worker_validates_and_materializes_structured_rows(monkeypatch):
    markdown = """
| Requirement | Status | Explanation | Evidence | Source file | Page | Confidence | Gap |
| --- | --- | --- | --- | --- | --- | --- | --- |
| REQ-1 | Supported | Met | quoted evidence | policy.pdf [source#page=3] | 3 | High | — |
"""
    claimed = {"_id": "job-1", "mode": "chat"}
    monkeypatch.setattr(application_module, "claim_evidence_matrix_job", lambda *_args: claimed)
    monkeypatch.setattr(
        application_module,
        "decrypt_evidence_matrix_job_input",
        lambda _job: (
            {
                "context": {},
                "attachment_evidence_scope": "knowledge_only",
                "messages": [{"role": "user", "content": "Evaluate"}],
            },
            {"oid": "user-1"},
        ),
    )
    monkeypatch.setattr(
        application_module,
        "update_evidence_matrix_job_progress",
        lambda *_args, **_kwargs: True,
    )

    async def execute(_request, _claims, _context):
        return {"message": {"role": "assistant", "content": markdown}, "context": {}}

    monkeypatch.setattr(application_module, "_execute_chat_request", execute)
    completed = {}

    def complete(_job_id, _worker_id, **kwargs):
        completed.update(kwargs)
        return kwargs

    monkeypatch.setattr(application_module, "complete_evidence_matrix_job", complete)
    application = Quart(__name__)
    async with application.app_context():
        await application_module._run_evidence_matrix_job("job-1")

    rows = completed["result"]["context"]["evidence_matrix"]["rows"]
    assert rows[0]["Requirement"] == "REQ-1"
    assert rows[0]["Source file"].startswith("policy.pdf")
