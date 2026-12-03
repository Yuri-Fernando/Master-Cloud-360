"""Exercise one synthetic object through S3, Azure Blob, GCS or OCI Object Storage on loopback."""

from contextlib import ExitStack
from hashlib import sha256
from urllib.parse import urlsplit
from uuid import uuid4

from cloud360.inventory import STORAGE_KIND

PAYLOAD = b"cloud360 object storage fixture v1\n"
PAYLOAD_HASH = sha256(PAYLOAD).hexdigest()
OBJECT = "fixture.txt"
# Default tenancy floci-oci assigns to unsigned requests; a fixed local identifier, not a real OCID.
OCI_TENANCY = "ocid1.tenancy.oc1..flocilocaltenancy0000000000000000000000000000000000000000"


def require_local_url(url, port):
    endpoint = urlsplit(url)
    if endpoint.scheme != "http" or endpoint.netloc != f"127.0.0.1:{port}":
        raise ValueError("SDK request escaped the loopback origin of this run")


def s3_operations(port, name, stack):
    import boto3
    from botocore.config import Config

    s3 = boto3.client(
        "s3", endpoint_url=f"http://127.0.0.1:{port}", region_name="us-east-1",
        aws_access_key_id="test", aws_secret_access_key="test",
        config=Config(s3={"addressing_style": "path"}, proxies={},
                      ignore_configured_endpoint_urls=True, connect_timeout=3,
                      read_timeout=10, retries={"total_max_attempts": 1}),
    )
    stack.callback(s3.close)

    def guard(request, **_):
        require_local_url(request.url, port)

    s3.meta.events.register_first("before-send.s3", guard)
    bucket = {"Bucket": name}
    obj = {"Bucket": name, "Key": OBJECT}

    def download():
        with s3.get_object(**obj)["Body"] as body:
            return body.read(len(PAYLOAD) + 1)

    return {
        "create_container": lambda: s3.create_bucket(**bucket),
        "list_containers": lambda: {item["Name"] for item in s3.list_buckets()["Buckets"]},
        "upload": lambda: s3.put_object(**obj, Body=PAYLOAD),
        "list_objects": lambda: {item["Key"] for item in s3.list_objects_v2(**bucket).get("Contents", ())},
        "download": download,
        "delete_object": lambda: s3.delete_object(**obj),
        "delete_container": lambda: s3.delete_bucket(**bucket),
    }


def blob_operations(port, name, stack):
    from base64 import b64encode
    from azure.core.pipeline.transport import RequestsTransport
    from azure.storage.blob import BlobServiceClient
    from requests import Session

    class LoopbackTransport(RequestsTransport):
        def send(self, request, **kwargs):
            require_local_url(request.url, port)
            return super().send(request, **kwargs)

    session = stack.enter_context(Session())
    session.trust_env = False
    transport = LoopbackTransport(session=session, session_owner=False, use_env_settings=False,
                                  connection_timeout=3, read_timeout=10)
    account = "cloud360lab"
    client = stack.enter_context(BlobServiceClient(
        account_url=f"http://127.0.0.1:{port}/{account}",
        credential={"account_name": account, "account_key": b64encode(b"synthetic-fixture").decode()},
        transport=transport, retry_total=0, api_version="2023-11-03",
    ))
    container = client.get_container_client(name)
    blob = container.get_blob_client(OBJECT)
    return {
        "create_container": container.create_container,
        "list_containers": lambda: {item.name for item in client.list_containers()},
        "upload": lambda: blob.upload_blob(PAYLOAD, overwrite=False),
        "list_objects": lambda: {item.name for item in container.list_blobs()},
        "download": lambda: blob.download_blob().readall(),
        "delete_object": blob.delete_blob,
        "delete_container": container.delete_container,
    }


def gcs_operations(port, name, stack):
    from functools import partial

    from google.auth.credentials import AnonymousCredentials
    from google.cloud.storage import Client
    from requests import Session

    class LoopbackSession(Session):
        def send(self, request, **kwargs):
            require_local_url(request.url, port)
            kwargs["allow_redirects"] = False
            return super().send(request, **kwargs)

    session = stack.enter_context(LoopbackSession())
    session.trust_env = False
    client = Client(project="floci-local", credentials=AnonymousCredentials(),
                    client_options={"api_endpoint": f"http://127.0.0.1:{port}"}, _http=session)
    bucket = client.bucket(name)
    obj = bucket.blob(OBJECT)
    options = {"retry": None, "timeout": 10}
    return {
        "create_container": partial(client.create_bucket, bucket, location="us-central1", **options),
        "list_containers": lambda: {item.name for item in client.list_buckets(**options)},
        "upload": partial(obj.upload_from_string, PAYLOAD, if_generation_match=0, **options),
        "list_objects": lambda: {item.name for item in bucket.list_blobs(**options)},
        # A fresh Blob builds its download URL from the run endpoint. The
        # emulator's returned mediaLink may contain its default port.
        "download": lambda: bucket.blob(OBJECT).download_as_bytes(**options),
        "delete_object": partial(obj.delete, **options),
        "delete_container": partial(bucket.delete, **options),
    }


def oci_session(port):
    """requests session pinned to this run's loopback origin (no proxies, no redirects)."""
    from requests import Session

    session = Session()
    session.trust_env = False
    session.max_redirects = 0
    base = f"http://127.0.0.1:{port}"

    def call(method, path, **kwargs):
        response = session.request(method, base + path, timeout=10, allow_redirects=False, **kwargs)
        require_local_url(response.url, port)
        response.raise_for_status()
        return response

    return session, call


def oci_operations(port, name, stack):
    session, call = oci_session(port)
    stack.callback(session.close)
    namespace = call("GET", "/n/").json()
    bucket, compartment = f"/n/{namespace}/b/{name}", {"compartmentId": OCI_TENANCY}

    def download():
        return call("GET", f"{bucket}/o/{OBJECT}").content[:len(PAYLOAD) + 1]

    return {
        "create_container": lambda: call("POST", f"/n/{namespace}/b/", json={"name": name, **compartment}),
        "list_containers": lambda: {row["name"] for row in call("GET", f"/n/{namespace}/b/", params=compartment).json()},
        "upload": lambda: call("PUT", f"{bucket}/o/{OBJECT}", data=PAYLOAD),
        "list_objects": lambda: {row["name"] for row in call("GET", f"{bucket}/o").json()["objects"]},
        "download": download,
        "delete_object": lambda: call("DELETE", f"{bucket}/o/{OBJECT}"),
        "delete_container": lambda: call("DELETE", bucket),
    }


def prove_storage(ops, name, check, observe=None):
    def contains(operation, item, expected=True):
        if (item in ops[operation]()) != expected:
            raise ValueError(f"unexpected membership after {operation}")

    def compare_hash():
        if sha256(ops["download"]()).hexdigest() != PAYLOAD_HASH:
            raise ValueError("download SHA-256 differs from the fixture")

    if observe is not None:
        observe("before")
    check("create_container", ops["create_container"])
    try:
        check("list_containers", lambda: contains("list_containers", name))
        check("upload", ops["upload"])
        try:
            check("list_objects", lambda: contains("list_objects", OBJECT))
            check("download_sha256", compare_hash)
            if observe is not None:
                observe("visible")
        finally:
            check("delete_object", ops["delete_object"])
        check("verify_object_removed", lambda: contains("list_objects", OBJECT, False))
    finally:
        check("delete_container", ops["delete_container"])
    check("verify_container_removed", lambda: contains("list_containers", name, False))
    if observe is not None:
        observe("after")


def run_storage(provider, port, check, inventory=None):
    name = f"cloud360-{uuid4().hex[:16]}"
    with ExitStack() as stack:
        factory = {"aws": s3_operations, "azure": blob_operations, "gcp": gcs_operations,
                   "oci": oci_operations}[provider]
        from cloud360.inventory import STORAGE_KIND

        operations = factory(port, name, stack)
        def observe(stage):
            kind = STORAGE_KIND[provider]
            check(f"inventory.{kind}.{stage}",
                  lambda: inventory.observe(kind, operations["list_containers"], stage, expected=name))

        prove_storage(operations, name, check, observe if inventory is not None else None)
