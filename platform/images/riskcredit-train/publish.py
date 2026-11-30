"""Publish the RiskCredit champion bundle to the configured S3 endpoint."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path


def publish(s3, bucket, prefix, root):
    """Publish the objects and manifest before moving the LATEST pointer."""
    paths = {f"{prefix}/{path.relative_to(root).as_posix()}": path
             for path in sorted(root.rglob("*")) if path.is_file()}
    if not paths or f"{prefix}/manifest.json" in paths:
        raise ValueError("invalid champion bundle")
    manifest = {"model": "riskcredit-champion", "prefix": prefix,
                "files": {key: sha256(path.read_bytes()).hexdigest() for key, path in paths.items()}}
    for key, path in paths.items():
        s3.upload_file(str(path), bucket, key)
    s3.put_object(Bucket=bucket, Key=f"{prefix}/manifest.json", Body=json.dumps(manifest, indent=2).encode())
    s3.put_object(Bucket=bucket, Key="riskcredit/champion/LATEST", Body=prefix.encode())
    return manifest


def main():
    import boto3

    bucket = os.environ.get("ARTIFACT_BUCKET", "argus-platform-lab-ml-artifacts")
    prefix = f"riskcredit/champion/{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    s3 = boto3.client("s3")
    try:
        s3.head_bucket(Bucket=bucket)
    except Exception:
        s3.create_bucket(Bucket=bucket)
    manifest = publish(s3, bucket, prefix, Path("artifacts/champion"))
    print(json.dumps({"bucket": bucket, "prefix": prefix, "files": len(manifest["files"])}))


if __name__ == "__main__":
    main()
