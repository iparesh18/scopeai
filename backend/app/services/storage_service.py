"""File storage — like a services/storageService.js using @aws-sdk/client-s3, with a local-disk fallback.

Where files go:
  - AWS_S3_BUCKET set in .env  -> raw briefs and exported documents are saved to S3.
  - AWS_S3_BUCKET empty        -> they are saved under LOCAL_STORAGE_DIR on this machine instead
                                  (like multer's diskStorage when you have no S3).
A storage problem never breaks a request: the error is printed and the app carries on.
"""

from pathlib import Path  # Object-style file paths — like Node's path + fs helpers in one

import boto3  # The official AWS SDK for Python — like the "aws-sdk" npm package

from app.config import settings


# ---------------------------------------------------------------------------
# is_storage_enabled
# How it works: S3 is "on" only when a bucket name is configured.
# ---------------------------------------------------------------------------
def is_storage_enabled():
    return bool(settings.AWS_S3_BUCKET)  # bool("") is False, bool("my-bucket") is True — like !!value in JS


# ---------------------------------------------------------------------------
# local_path_for
# How it works:
#   1. Joins LOCAL_STORAGE_DIR and the key, e.g. local_storage/briefs/<id>/brief.txt.
#   2. Refuses keys that would escape that folder (like "../secrets"), so a
#      key can never write outside the storage folder.
# ---------------------------------------------------------------------------
def local_path_for(key):
    base = Path(settings.LOCAL_STORAGE_DIR).resolve()
    path = (base / key).resolve()
    if not path.is_relative_to(base):
        raise ValueError(f"Storage key leaves the storage folder: {key}")
    return path


# ---------------------------------------------------------------------------
# upload_file
# How it works:
#   1. If S3 is on: creates an S3 client (boto3 finds the AWS keys in the
#      environment, or the IAM role on EC2) and uploads the bytes under `key`
#      — like s3.send(new PutObjectCommand({ Bucket, Key, Body, ContentType })).
#   2. If S3 is off: writes the bytes to LOCAL_STORAGE_DIR/key instead
#      (creating folders as needed, like fs.mkdirSync(dir, { recursive: true })).
#   3. Returns the key on success. On any error, prints it and returns None.
# ---------------------------------------------------------------------------
def upload_file(key, file_bytes, content_type):
    try:
        if is_storage_enabled():
            s3 = boto3.client("s3", region_name=settings.AWS_REGION)
            s3.put_object(Bucket=settings.AWS_S3_BUCKET, Key=key, Body=file_bytes, ContentType=content_type)
        else:
            path = local_path_for(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(file_bytes)  # Like fs.writeFileSync(path, buffer)
        return key
    except Exception as error:
        print(f"[storage] saving {key} failed, continuing without it: {error}")
        return None


# ---------------------------------------------------------------------------
# download_file  (used by tests and handy for debugging)
# How it works: reads a file back from S3 (or from the local folder when S3 is
# off) and returns its bytes. Returns None if it's missing or the read fails.
# ---------------------------------------------------------------------------
def download_file(key):
    try:
        if is_storage_enabled():
            s3 = boto3.client("s3", region_name=settings.AWS_REGION)
            response = s3.get_object(Bucket=settings.AWS_S3_BUCKET, Key=key)
            return response["Body"].read()
        path = local_path_for(key)
        if not path.exists():
            return None
        return path.read_bytes()
    except Exception as error:
        print(f"[storage] reading {key} failed: {error}")
        return None
