"""OCI Queue on floci-oci: delivery, visibility timeout, dead-letter queue and cleanup.

Called by ``cloud360.sandbox`` for the ``oci`` provider. Uses the same loopback-pinned
session as the Object Storage workflow. The queue is created with
``deadLetterQueueDeliveryCount=2``: one message is consumed and deleted (no redelivery),
another is received twice without delete and must end up in the DLQ.
"""

from hashlib import sha256
from time import monotonic, sleep
from uuid import uuid4

from cloud360.storage import OCI_TENANCY, oci_session

API = "/20210201"
CONTENT = "cloud360 queue fixture v1"
CONTENT_HASH = sha256(CONTENT.encode()).hexdigest()
VISIBILITY = 1
MAX_DELIVERIES = 2


def run_queue(port, check):
    session, call = oci_session(port)
    try:
        return _run(call, check)
    finally:
        session.close()


def _run(call, check):
    name = f"cloud360-{uuid4().hex[:12]}"

    def work_request(response):
        request_id = response.headers["opc-work-request-id"]
        deadline = monotonic() + 30
        while monotonic() < deadline:
            row = call("GET", f"{API}/workRequests/{request_id}").json()
            if row["status"] == "SUCCEEDED":
                return row
            if row["status"] in ("FAILED", "CANCELED"):
                raise RuntimeError(f"work request {row['status']}")
            sleep(0.3)
        raise TimeoutError("work request did not finish")

    def create():
        row = work_request(call("POST", f"{API}/queues", json={
            "compartmentId": OCI_TENANCY, "displayName": name, "visibilityInSeconds": VISIBILITY,
            "deadLetterQueueDeliveryCount": MAX_DELIVERIES, "retentionInSeconds": 3600}))
        return next(item["identifier"] for item in row["resources"] if "queue" in item["identifier"])

    def receive():
        return call("GET", f"{API}/queues/{queue}/messages",
                    params={"visibilityInSeconds": VISIBILITY, "timeoutInSeconds": 0, "limit": 1}).json()["messages"]

    def stats():
        return call("GET", f"{API}/queues/{queue}/stats").json()

    def expect(condition, message):
        if not condition:
            raise ValueError(message)

    def listed():
        return {row["id"] for row in call("GET", f"{API}/queues", params={"compartmentId": OCI_TENANCY}).json()["items"]}

    queue = check("create_queue", create)
    try:
        check("verify_queue_listed", lambda: expect(queue in listed(), "queue not listed"))
        check("put_message", lambda: call("POST", f"{API}/queues/{queue}/messages",
                                          json={"messages": [{"content": CONTENT}]}))
        first = check("get_message", receive)
        check("verify_message_sha256", lambda: expect(
            len(first) == 1 and sha256(first[0]["content"].encode()).hexdigest() == CONTENT_HASH, "content differs"))
        check("delete_message", lambda: call("DELETE", f"{API}/queues/{queue}/messages/{first[0]['receipt']}"))

        def no_redelivery():
            sleep(VISIBILITY + 0.5)
            expect(receive() == [], "deleted message was delivered again")

        check("verify_no_redelivery", no_redelivery)
        check("put_poison_message", lambda: call("POST", f"{API}/queues/{queue}/messages",
                                                 json={"messages": [{"content": "poison"}]}))

        def exhaust_deliveries():
            counts = []
            for _ in range(MAX_DELIVERIES):
                rows = receive()
                expect(len(rows) == 1, "poison message missing before the limit")
                counts.append(rows[0]["deliveryCount"])
                sleep(VISIBILITY + 0.3)
            expect(counts == list(range(1, MAX_DELIVERIES + 1)), f"delivery counts {counts}")
            expect(receive() == [], "message still delivered after the limit")

        check("deliveries_exhausted_without_delete", exhaust_deliveries)

        def in_dlq():
            row = stats()
            expect(row["dlq"]["visibleMessages"] == 1 and row["queue"]["visibleMessages"] == 0,
                   f"unexpected stats {row}")

        check("verify_message_in_dlq", in_dlq)
    finally:
        check("delete_queue", lambda: work_request(call("DELETE", f"{API}/queues/{queue}")))
    check("verify_queue_removed", lambda: expect(queue not in listed(), "queue still listed"))
    return {"queue_fixture_sha256": CONTENT_HASH, "dead_letter_after": MAX_DELIVERIES}
