"""Publish and acknowledge one synthetic Pub/Sub message on a local gRPC channel."""

from contextlib import contextmanager
from functools import partial
from hashlib import sha256
from time import monotonic, sleep
from uuid import uuid4

MESSAGE = b"cloud360 pubsub fixture v1\n"
MESSAGE_HASH = sha256(MESSAGE).hexdigest()
ACK_DEADLINE = 10
PROJECT = "floci-local"


def prove_pubsub(operations, check, observe=None):
    if observe is not None:
        observe("before")
    check("create_topic", operations["create_topic"])
    try:
        check("create_subscription", operations["create_subscription"])
        try:
            message_id = check("publish_message", operations["publish_message"])
            receipt = check("pull_message", operations["pull_message"])

            def verify_message():
                if not message_id or receipt.message.message_id != message_id:
                    raise ValueError("received message ID differs from published ID")
                if sha256(receipt.message.data).hexdigest() != MESSAGE_HASH or not receipt.ack_id:
                    raise ValueError("received payload or acknowledgment ID is invalid")

            check("verify_message_sha256", verify_message)
            check("acknowledge_message", lambda: operations["acknowledge_message"](receipt.ack_id))
            check("verify_no_redelivery", operations["verify_no_redelivery"])
            if observe is not None:
                observe("visible")
        finally:
            check("delete_subscription", operations["delete_subscription"])
        check("verify_subscription_removed", operations["verify_subscription_removed"])
    finally:
        check("delete_topic", operations["delete_topic"])
    check("verify_topic_removed", operations["verify_topic_removed"])
    if observe is not None:
        observe("after")


@contextmanager
def pubsub_clients(port):
    import grpc
    from google.pubsub_v1.services.publisher import PublisherClient
    from google.pubsub_v1.services.publisher.transports.grpc import PublisherGrpcTransport
    from google.pubsub_v1.services.subscriber import SubscriberClient
    from google.pubsub_v1.services.subscriber.transports.grpc import SubscriberGrpcTransport

    if type(port) is not int or not 0 < port <= 65535:
        raise ValueError("invalid local Pub/Sub port")
    with grpc.insecure_channel(f"127.0.0.1:{port}", options=[("grpc.enable_http_proxy", 0)]) as channel:
        yield (PublisherClient(transport=PublisherGrpcTransport(channel=channel)),
               SubscriberClient(transport=SubscriberGrpcTransport(channel=channel)))


def run_pubsub(port, check, inventory=None):
    from google.api_core.exceptions import NotFound

    name = f"cloud360-{uuid4().hex[:16]}"
    topic = f"projects/{PROJECT}/topics/{name}"
    subscription = f"projects/{PROJECT}/subscriptions/{name}"
    with pubsub_clients(port) as (publisher, subscriber):
        def rpc(call, **request):
            return call(request=request, retry=None, timeout=8)

        def publish():
            reply = rpc(publisher.publish, topic=topic, messages=[{"data": MESSAGE}])
            if len(reply.message_ids) != 1:
                raise ValueError("publish did not return one message ID")
            return reply.message_ids[0]

        def pull():
            return rpc(subscriber.pull, subscription=subscription, max_messages=1,
                       return_immediately=True).received_messages

        def receive():
            deadline = monotonic() + 12
            while monotonic() < deadline:
                messages = pull()
                if messages:
                    return messages[0]
                sleep(0.2)
            raise TimeoutError("no Pub/Sub message delivered")

        def verify_no_redelivery():
            sleep(ACK_DEADLINE + 1)
            if pull():
                raise ValueError("message was redelivered after acknowledgment")

        def verify_removed(call, **request):
            try:
                rpc(call, **request)
            except NotFound:
                return
            raise ValueError("Pub/Sub resource still exists")

        def observe(stage):
            listings = (
                ("pubsub.topic", topic, lambda: (
                    item.name for item in rpc(publisher.list_topics, project=f"projects/{PROJECT}"))),
                ("pubsub.subscription", subscription, lambda: (
                    item.name for item in rpc(subscriber.list_subscriptions, project=f"projects/{PROJECT}"))),
            )
            for kind, expected, listing in listings:
                check(f"inventory.{kind}.{stage}",
                      lambda: inventory.observe(kind, listing, stage, expected=expected))

        prove_pubsub({
            "create_topic": partial(rpc, publisher.create_topic, name=topic),
            "create_subscription": partial(rpc, subscriber.create_subscription, name=subscription,
                                           topic=topic, ack_deadline_seconds=ACK_DEADLINE),
            "publish_message": publish,
            "pull_message": receive,
            "acknowledge_message": lambda ack_id: rpc(subscriber.acknowledge, subscription=subscription,
                                                       ack_ids=[ack_id]),
            "verify_no_redelivery": verify_no_redelivery,
            "delete_subscription": partial(rpc, subscriber.delete_subscription, subscription=subscription),
            "verify_subscription_removed": partial(verify_removed, subscriber.get_subscription,
                                                   subscription=subscription),
            "delete_topic": partial(rpc, publisher.delete_topic, topic=topic),
            "verify_topic_removed": partial(verify_removed, publisher.get_topic, topic=topic),
        }, check, observe if inventory is not None else None)
