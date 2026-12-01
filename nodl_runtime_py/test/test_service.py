# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Tests of destroy_service, with a lifecycle node whose async handler answers after deactivation."""

import time

import pytest
import rclpy
from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor
from rclpy.lifecycle import TransitionCallbackReturn as Result
from rclpy.task import Future
from std_srvs.srv import Trigger

from nodl_runtime_py import Managed
from nodl_runtime_py._service import destroy_service
from nodl_runtime_py.lifecycle import LifecycleNode

SUCCESS = Result.SUCCESS
TIMEOUT_S = 10


class Warnings:
    """Stands in for the logger of a node and records its warnings."""

    def __init__(self):
        self.messages = []

    def warning(self, message):
        self.messages.append(message)


class AsyncServiceNode(LifecycleNode):
    """Serves ``~/trigger`` while active, from a handler that answers once the test resolves ``gate``."""

    def __init__(self):
        super().__init__('async_service_node')
        self.warnings = Warnings()
        self.gate = Future()
        self.started = 0
        self.srv = Managed(
            self,
            lambda: self.create_service(Trigger, '~/trigger', self.on_trigger),
            lambda service: destroy_service(self, service),
        )

    def get_logger(self):
        return self.warnings

    async def on_trigger(self, request, response):
        self.started += 1
        await self.gate
        response.success = True
        return response


@pytest.fixture(params=[SingleThreadedExecutor, MultiThreadedExecutor], ids=['single', 'multi'])
def executor(request, rclpy_context):
    executor = request.param()
    yield executor
    executor.shutdown()


@pytest.fixture
def node(executor):
    node = AsyncServiceNode()
    executor.add_node(node)
    assert SUCCESS == node.trigger_configure()
    assert SUCCESS == node.trigger_activate()
    yield node
    node.destroy_node()


@pytest.fixture
def client(executor, node):
    caller = rclpy.create_node('async_service_caller')
    executor.add_node(caller)
    client = caller.create_client(Trigger, '/async_service_node/trigger')
    yield client
    caller.destroy_node()


def spin_until(executor, predicate):
    """Spin ``executor`` until ``predicate`` holds, and fail after ``TIMEOUT_S``."""
    deadline = time.monotonic() + TIMEOUT_S
    while not predicate():
        assert time.monotonic() < deadline
        executor.spin_once(timeout_sec=0.05)


def request(executor, client):
    assert client.wait_for_service(timeout_sec=TIMEOUT_S)
    return client.call_async(Trigger.Request())


def test_a_response_after_deactivation_is_dropped_with_a_warning(executor, node, client):
    future = request(executor, client)
    spin_until(executor, lambda: 1 == node.started)
    assert SUCCESS == node.trigger_deactivate()

    node.gate.set_result(None)
    spin_until(executor, lambda: node.warnings.messages)
    # Spin on, so that an exception that the executor holds back surfaces too.
    for _ in range(20):
        executor.spin_once(timeout_sec=0.05)

    assert ["Dropped the response of service '/async_service_node/trigger', the service no longer exists"] == (
        node.warnings.messages
    )
    assert not future.done()


def test_the_service_answers_again_after_reactivation(executor, node, client):
    request(executor, client)
    spin_until(executor, lambda: 1 == node.started)
    assert SUCCESS == node.trigger_deactivate()
    node.gate.set_result(None)
    spin_until(executor, lambda: node.warnings.messages)

    assert SUCCESS == node.trigger_activate()
    future = request(executor, client)
    spin_until(executor, future.done)
    assert future.result().success
    assert 1 == len(node.warnings.messages)


def test_a_response_before_deactivation_is_sent_without_a_warning(executor, node, client):
    node.gate.set_result(None)
    future = request(executor, client)
    spin_until(executor, future.done)
    assert SUCCESS == node.trigger_deactivate()

    assert future.result().success
    assert [] == node.warnings.messages
