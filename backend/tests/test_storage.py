"""Tests for the optional S3 storage. Uses moto, a fake AWS that runs inside Python
(like aws-sdk-client-mock in Node), so no real AWS account or keys are needed."""

import boto3
import pytest
from moto import mock_aws

from app.config import settings
from app.services import storage_service

TEST_BUCKET = "scopeai-test-bucket"


# ---------------------------------------------------------------------------
# fake_s3  (fixture)
# How it works:
#   1. Sets fake AWS keys so boto3 never touches a real account.
#   2. Turns S3 "on" by setting a bucket name (monkeypatch undoes it after the test).
#   3. Starts moto's fake AWS, creates the bucket, and hands the test an S3 client.
# ---------------------------------------------------------------------------
@pytest.fixture
def fake_s3(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setattr(settings, "AWS_S3_BUCKET", TEST_BUCKET)
    monkeypatch.setattr(settings, "AWS_REGION", "us-east-1")
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket=TEST_BUCKET)
        yield s3


def test_no_bucket_saves_to_local_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "AWS_S3_BUCKET", None)
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path))  # tmp_path = a fresh temp folder per test
    assert storage_service.is_storage_enabled() is False
    assert storage_service.upload_file("briefs/abc/brief.txt", b"hello", "text/plain") == "briefs/abc/brief.txt"
    assert (tmp_path / "briefs" / "abc" / "brief.txt").read_bytes() == b"hello"
    assert storage_service.download_file("briefs/abc/brief.txt") == b"hello"


def test_local_storage_refuses_keys_outside_the_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "AWS_S3_BUCKET", None)
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "store"))
    assert storage_service.upload_file("../escape.txt", b"nope", "text/plain") is None
    assert not (tmp_path / "escape.txt").exists()


def test_upload_and_download_round_trip(fake_s3):
    key = storage_service.upload_file("briefs/abc/brief.txt", b"hello brief", "text/plain")
    assert key == "briefs/abc/brief.txt"
    assert storage_service.download_file(key) == b"hello brief"


def test_upload_failure_returns_none(fake_s3, monkeypatch):
    monkeypatch.setattr(settings, "AWS_S3_BUCKET", "bucket-that-does-not-exist")
    assert storage_service.upload_file("x.txt", b"hello", "text/plain") is None


def test_create_brief_saves_raw_text_to_s3(client, created_ids, fake_s3):
    response = client.post("/briefs", data={"text": "We need a booking app for our yoga studio."})
    assert response.status_code == 201
    brief_id = response.json()["brief_id"]
    created_ids.append(brief_id)

    saved = storage_service.download_file(f"briefs/{brief_id}/brief.txt")
    assert saved == b"We need a booking app for our yoga studio."


def test_create_brief_without_s3_still_works(client, created_ids, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "AWS_S3_BUCKET", None)
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path))
    response = client.post("/briefs", data={"text": "Simple brief"})
    assert response.status_code == 201
    brief_id = response.json()["brief_id"]
    created_ids.append(brief_id)
    assert (tmp_path / "briefs" / brief_id / "brief.txt").read_bytes() == b"Simple brief"
