# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Runtime test for callback groups assigned to generated clients and action endpoints."""

import enum
import importlib.util
import os
import threading
import time
import uuid
from pathlib import Path

import pytest
import rclpy
from example_interfaces.action import Fibonacci
from rclpy.action import ActionClient, ActionServer
from rclpy.action.client import ClientGoalHandle
from rclpy.executors import MultiThreadedExecutor
from rclpy.lifecycle import TransitionCallbackReturn
from rclpy.node import Node
from std_msgs.msg import Empty
from std_srvs.srv import Trigger

from nodl_runtime_py.gated import Gated

_WAIT = 5.0
_HANDLER_BOUND = 1.0

# Each generated module is a separate package of the same name, so it is loaded from its file.
_GENERATED = Path(os.environ['NODL_GENERATED_DIR'])


def _load(variant):
    target = f'py_callback_endpoints_{variant}_base'
    path = _GENERATED / target / 'nodl_generated' / 'test_nodl_generators' / f'{target}.py'
    spec = importlib.util.spec_from_file_location(target, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, ''.join(part.capitalize() for part in target.split('_')))


class Mode(enum.Enum):
    """What the ``work`` handler does while it occupies its callback group."""

    BLOCK = enum.auto()  # Wait until the test releases it.
    CALL_PEER = enum.auto()  # Wait for a service client response.
    CALL_REMOTE = enum.auto()  # Wait for an action client result.


def _endpoint(member):
    """Return the client of a member, which is a gate on a lifecycle node."""
    return member.get() if isinstance(member, Gated) else member


def _wait_for(future, deadline):
    """Wait for a future from a thread that is not spinning, which a done callback signals."""
    done = threading.Event()
    future.add_done_callback(lambda _: done.set())
    return done.wait(max(0.0, deadline - time.monotonic()))


class _Work:
    """The ``work`` handler, which occupies its callback group until released or until its wait ends."""

    def __init__(self, mode):
        self.mode = mode
        self.entered = threading.Event()
        self.release = threading.Event()
        self.settled = threading.Event()
        self.outcome = False
        self.calls = 0

    def handle(self, node):
        self.calls += 1
        if 1 == self.calls:
            self.entered.set()
        deadline = time.monotonic() + _HANDLER_BOUND
        if Mode.BLOCK is self.mode:
            self.release.wait(10.0)
            return
        if Mode.CALL_PEER is self.mode:
            self.outcome = self._call_peer(node, deadline)
        else:
            self.outcome = self._call_remote(node, deadline)
        self.settled.set()

    def _call_peer(self, node, deadline):
        return _wait_for(_endpoint(node.cli_peer).call_async(Trigger.Request()), deadline)

    def _call_remote(self, node, deadline):
        client = _endpoint(node.action_cli_remote)
        goal = client.send_goal_async(Fibonacci.Goal())
        if not _wait_for(goal, deadline):
            return False
        return _wait_for(goal.result().get_result_async(), deadline)


def _processor(base, work, **kwargs):
    class Processor(base):
        def on_work(self, msg):
            work.handle(self)

        def execute_count(self, goal_handle):
            goal_handle.succeed()
            return Fibonacci.Result()

    return Processor(**kwargs)


class _Driver:
    """A plain node that publishes ``work`` and plays the remote service and action server and an action client."""

    def __init__(self, namespace):
        self.node = Node('driver', namespace=namespace)
        self.publisher = self.node.create_publisher(Empty, 'work', 10)
        self.peer = self.node.create_service(Trigger, 'peer', self._on_peer)
        self.count = ActionClient(self.node, Fibonacci, 'count')
        self.remote = ActionServer(self.node, Fibonacci, 'remote', self._execute_remote)

    @staticmethod
    def _on_peer(request, response):
        response.success = True
        return response

    @staticmethod
    def _execute_remote(goal_handle):
        goal_handle.succeed()
        return Fibonacci.Result()

    def destroy(self):
        self.count.destroy()
        self.remote.destroy()
        self.node.destroy_node()


@pytest.fixture
def ros_context():
    rclpy.init()
    try:
        yield
    finally:
        rclpy.shutdown()


@pytest.fixture
def namespace():
    # Avoid sharing topics with other ROS integration tests in colcon's parallel run.
    return f'/nodl_callback_endpoints_{uuid.uuid4().hex}'


@pytest.fixture
def spin(ros_context):
    """Spin the given nodes in a multi-threaded executor, and release blocked handlers however the test ends."""
    executors = []
    works = []

    def start(work, *nodes):
        works.append(work)
        executor = MultiThreadedExecutor(num_threads=4)
        for node in nodes:
            executor.add_node(node)
        thread = threading.Thread(target=executor.spin)
        thread.start()
        executors.append((executor, thread))

    try:
        yield start
    finally:
        for work in works:
            work.release.set()
        for executor, thread in executors:
            executor.shutdown()
            thread.join(_WAIT)


@pytest.fixture
def processor_of(ros_context, namespace):
    """Build a processor of a variant with its driver, destroyed after the test."""
    created = []

    def build(variant, mode):
        work = _Work(mode)
        node = _processor(_load(variant), work, namespace=namespace)
        driver = _Driver(namespace)
        created.append((node, driver))
        return node, driver, work

    try:
        yield build
    finally:
        for node, driver in created:
            driver.destroy()
            node.destroy_node()


def _poll(predicate, timeout=_WAIT):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not predicate():
        time.sleep(0.01)
    return predicate()


def _start_work(node, driver, work, spin):
    """Spin both nodes, publish ``work`` once its subscription is matched, and wait for the handler to start."""
    spin(work, node, driver.node)
    assert _endpoint(node.cli_peer).wait_for_service(_WAIT)
    assert _endpoint(node.action_cli_remote).wait_for_server(_WAIT)
    assert _poll(lambda: driver.publisher.get_subscription_count() == 1)
    driver.publisher.publish(Empty())
    assert work.entered.wait(_WAIT)


def _check_client_wait(node, driver, work, spin, *, concurrent):
    """The handler waits for a client response, which arrives only when the client has its own group."""
    _start_work(node, driver, work, spin)
    assert work.settled.wait(3 * _HANDLER_BOUND)
    assert work.outcome is concurrent


def _check_action_server(node, driver, work, spin, *, concurrent):
    """The action server accepts a goal while the handler blocks, which holds only when it has its own group."""
    _start_work(node, driver, work, spin)
    assert driver.count.wait_for_server(_WAIT)
    goal = driver.count.send_goal_async(Fibonacci.Goal())
    accepted = threading.Event()
    goal.add_done_callback(lambda _: accepted.set())
    assert accepted.wait(3.0 if concurrent else 0.3) is concurrent
    work.release.set()
    assert accepted.wait(3.0)
    handle = goal.result()
    assert isinstance(handle, ClientGoalHandle)
    assert handle.accepted
    result = handle.get_result_async()
    finished = threading.Event()
    result.add_done_callback(lambda _: finished.set())
    assert finished.wait(3.0)
    assert result.result().status == 4  # GoalStatus.STATUS_SUCCEEDED


@pytest.mark.parametrize('variant,concurrent', [('separate', True), ('shared', False)])
def test_service_client_wait_while_handler_waits(processor_of, spin, variant, concurrent):
    node, driver, work = processor_of(variant, Mode.CALL_PEER)
    _check_client_wait(node, driver, work, spin, concurrent=concurrent)


@pytest.mark.parametrize('variant,concurrent', [('separate', True), ('shared', False)])
def test_action_client_wait_while_handler_waits(processor_of, spin, variant, concurrent):
    node, driver, work = processor_of(variant, Mode.CALL_REMOTE)
    _check_client_wait(node, driver, work, spin, concurrent=concurrent)


@pytest.mark.parametrize('variant,concurrent', [('separate', True), ('shared', False)])
def test_action_server_progress_while_handler_blocks(processor_of, spin, variant, concurrent):
    node, driver, work = processor_of(variant, Mode.BLOCK)
    _check_action_server(node, driver, work, spin, concurrent=concurrent)


def _groups(node):
    """Return the groups of the subscription, service client, action server and action client."""
    subscription = next(s for s in node.subscriptions if s.topic_name.endswith('/work'))
    return (
        subscription.callback_group,
        _endpoint(node.cli_peer).callback_group,
        node.action_srv_count.callback_group,
        _endpoint(node.action_cli_remote).callback_group,
    )


def test_separate_groups_register_every_endpoint_apart_from_the_default(processor_of):
    node, _, _ = processor_of('separate', Mode.BLOCK)
    groups = _groups(node)
    assert len({id(group) for group in groups}) == 4
    assert node.default_callback_group not in groups


def test_shared_group_registers_every_endpoint_together(processor_of):
    node, _, _ = processor_of('shared', Mode.BLOCK)
    groups = _groups(node)
    assert all(group is groups[0] for group in groups)
    assert groups[0] is not node.default_callback_group


def test_lifecycle_clients_keep_their_groups_across_transitions(processor_of, spin):
    node, driver, work = processor_of('lifecycle', Mode.CALL_PEER)
    assert node.cli_peer.get() is None
    serving = node.action_srv_count.callback_group
    assert node.trigger_configure() == TransitionCallbackReturn.SUCCESS
    assert node.trigger_activate() == TransitionCallbackReturn.SUCCESS
    peer = node.cli_peer.get().callback_group
    calling = node.action_cli_remote.get().callback_group
    assert node.default_callback_group not in (peer, serving, calling)
    assert len({id(group) for group in (peer, serving, calling)}) == 3

    assert node.trigger_deactivate() == TransitionCallbackReturn.SUCCESS
    assert node.trigger_activate() == TransitionCallbackReturn.SUCCESS
    assert node.cli_peer.get().callback_group is peer
    assert node.action_srv_count.callback_group is serving
    assert node.action_cli_remote.get().callback_group is calling
    _check_client_wait(node, driver, work, spin, concurrent=True)
