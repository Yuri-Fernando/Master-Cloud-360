import unittest
from unittest.mock import patch

from cloud360 import catalog, oci_queue


class Response:
    def __init__(self, body=None, headers=None):
        self._body, self.headers = body, headers or {}

    def json(self):
        return self._body


class FakeQueueService:
    """Minimal in-memory OCI Queue with visibility, delivery counts and a DLQ."""

    def __init__(self, dlq_works=True):
        self.queues, self.requests, self.dlq_works = {}, {}, dlq_works

    def __call__(self, method, path, params=None, json=None):
        api = oci_queue.API
        if method == "POST" and path == f"{api}/queues":
            queue = "ocid1.queue.oc1..fixture"
            self.queues[queue] = {"limit": json["deadLetterQueueDeliveryCount"], "messages": [], "dlq": 0}
            return self.work("q", queue)
        if method == "GET" and path.startswith(f"{api}/workRequests/"):
            return Response(self.requests[path.rsplit("/", 1)[1]])
        if method == "GET" and path == f"{api}/queues":
            return Response({"items": [{"id": key} for key in self.queues]})
        queue = path.split("/")[3]
        state = self.queues[queue]
        if method == "DELETE" and path == f"{api}/queues/{queue}":
            del self.queues[queue]
            return self.work("d", queue)
        if method == "POST" and path.endswith("/messages"):
            for row in json["messages"]:
                state["messages"].append({"content": row["content"], "deliveryCount": 0, "hidden": False})
            return Response({})
        if method == "GET" and path.endswith("/messages"):
            for message in list(state["messages"]):
                message["hidden"] = False  # every fake read happens after the visibility window
                if message["deliveryCount"] >= state["limit"] and self.dlq_works:
                    state["messages"].remove(message)
                    state["dlq"] += 1
            visible = [m for m in state["messages"] if not m["hidden"]][:1]
            for message in visible:
                message["deliveryCount"] += 1
                message["receipt"] = f"r{id(message)}-{message['deliveryCount']}"
            return Response({"messages": [{k: m[k] for k in ("content", "deliveryCount", "receipt")}
                                          for m in visible]})
        if method == "DELETE" and "/messages/" in path:
            receipt = path.rsplit("/", 1)[1]
            state["messages"] = [m for m in state["messages"] if m.get("receipt") != receipt]
            return Response({})
        if method == "GET" and path.endswith("/stats"):
            return Response({"queue": {"visibleMessages": len(state["messages"])},
                             "dlq": {"visibleMessages": state["dlq"]}})
        raise AssertionError(f"unexpected call {method} {path}")

    def work(self, prefix, queue):
        request_id = f"{prefix}{len(self.requests)}"
        self.requests[request_id] = {"status": "SUCCEEDED", "resources": [{"identifier": queue}]}
        return Response(headers={"opc-work-request-id": request_id})


class OciQueueTests(unittest.TestCase):
    def run_flow(self, service):
        steps = []

        def check(name, action):
            try:
                result = action()
            except Exception:
                steps.append((name, "FAIL"))
                raise
            steps.append((name, "PASS"))
            return result

        with patch.object(oci_queue, "sleep"):
            try:
                oci_queue._run(service, check)
            except ValueError:
                pass
        return steps

    def test_flow_names_match_the_catalog_queue_proof(self):
        steps = self.run_flow(FakeQueueService())
        self.assertEqual([name for name, status in steps if status == "PASS"], list(catalog.QUEUE))
        self.assertTrue(all(status == "PASS" for _, status in steps))

    def test_missing_dead_letter_routing_fails_and_still_cleans_up(self):
        service = FakeQueueService(dlq_works=False)
        steps = dict(self.run_flow(service))
        self.assertEqual(steps["deliveries_exhausted_without_delete"], "FAIL")
        self.assertEqual(steps["delete_queue"], "PASS")
        self.assertEqual(service.queues, {})


if __name__ == "__main__":
    unittest.main()
