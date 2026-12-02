# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""A generated lifecycle node drops the response that its async service handler sends after deactivation."""

import time

import pytest
import rclpy
from example_interfaces.srv import AddTwoInts
from node_impl import DeferredServicesNode
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import SingleThreadedExecutor
from rclpy.lifecycle import TransitionCallbackReturn
from rclpy.task import Future

SUCCESS = TransitionCallbackReturn.SUCCESS
TIMEOUT_S = 10
DROPPED = "Dropped the response of service '/deferred_services_node/add_two_ints', the service no longer exists"


class Warnings:
    """Stands in for the logger of a node and records its warnings."""

    def __init__(self):
        self.messages = []

    def warning(self, message):
        self.messages.append(message)


@pytest.fixture
def rig():
    rclpy.init()
    executor = SingleThreadedExecutor()
    node = DeferredServicesNode()
    # The runtime logs the warning through the logger of the node.
    warnings = Warnings()
    node.get_logger = lambda: warnings
    # The backend holds each request until the test resolves the gate.
    backend = rclpy.create_node('backend')
    gate = Future()
    requests = []

    async def hold(request, response):
        requests.append(request)
        await gate
        response.sum = request.a + request.b
        return response

    backend.create_service(AddTwoInts, '/backend/add_two_ints', hold, callback_group=ReentrantCallbackGroup())
    caller = rclpy.create_node('caller')
    client = caller.create_client(AddTwoInts, '/deferred_services_node/add_two_ints')
    nodes = (node, backend, caller)
    for each in nodes:
        executor.add_node(each)
    assert SUCCESS == node.trigger_configure()
    assert SUCCESS == node.trigger_activate()

    def spin_until(predicate, timeout_s=TIMEOUT_S):
        deadline = time.monotonic() + timeout_s
        while not predicate():
            if time.monotonic() > deadline:
                return False
            executor.spin_once(timeout_sec=0.05)
        return True

    def call(a, b):
        assert client.wait_for_service(timeout_sec=TIMEOUT_S)
        return client.call_async(AddTwoInts.Request(a=a, b=b))

    try:
        yield node, warnings, gate, requests, spin_until, call
    finally:
        executor.shutdown()
        for each in nodes:
            each.destroy_node()
        rclpy.shutdown()


def test_a_request_pending_at_deactivation_gets_no_response_and_the_service_answers_again(rig):
    node, warnings, gate, requests, spin_until, call = rig
    future = call(2, 3)
    assert spin_until(lambda: requests)
    assert SUCCESS == node.trigger_deactivate()

    gate.set_result(None)
    assert spin_until(lambda: warnings.messages)
    assert not spin_until(future.done, timeout_s=1.0)
    assert [DROPPED] == warnings.messages

    assert SUCCESS == node.trigger_activate()
    future = call(4, 5)
    assert spin_until(future.done)
    assert 9 == future.result().sum
    assert [DROPPED] == warnings.messages
