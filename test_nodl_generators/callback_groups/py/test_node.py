# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Runtime test for callback groups assigned to generated subscriptions and service servers."""

import gc
import importlib.util
import os
import threading
import time
import uuid
from pathlib import Path

import pytest
import rclpy
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.lifecycle import TransitionCallbackReturn
from rclpy.node import Node
from rclpy.service import Service
from rclpy.subscription import Subscription
from std_msgs.msg import Empty
from std_srvs.srv import Trigger

_WAIT = 5.0

# Each generated module is a separate package of the same name, so it is loaded from its file.
_GENERATED = Path(os.environ['NODL_GENERATED_DIR'])


def _load(variant):
    target = f'py_callback_{variant}_base'
    path = _GENERATED / target / 'nodl_generated' / 'test_nodl_generators' / f'{target}.py'
    spec = importlib.util.spec_from_file_location(target, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, ''.join(part.capitalize() for part in target.split('_')))


class _Work:
    """Blocks the first ``work`` handler until released."""

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def handle(self):
        self.calls += 1
        if 1 == self.calls:
            self.entered.set()
        self.release.wait(10.0)


def _processor(base, work, **kwargs):
    class Processor(base):
        def on_work(self, msg):
            work.handle()

        def on_status(self, request, response):
            response.success = True
            return response

    return Processor(**kwargs)


@pytest.fixture
def ros_context():
    rclpy.init()
    try:
        yield
    finally:
        rclpy.shutdown()


@pytest.fixture
def work():
    state = _Work()
    try:
        yield state
    finally:
        # A failed assertion must still unblock the handler before the executor shuts down.
        state.release.set()


@pytest.fixture
def namespace():
    # Avoid sharing topics with other ROS integration tests in colcon's parallel run.
    return f'/nodl_callback_groups_{uuid.uuid4().hex}'


@pytest.fixture
def spin(ros_context, work):
    """Spin the given nodes in a multi-threaded executor until the test ends."""
    executors = []

    def start(*nodes):
        executor = MultiThreadedExecutor(num_threads=3)
        for node in nodes:
            executor.add_node(node)
        thread = threading.Thread(target=executor.spin)
        thread.start()
        executors.append((executor, thread))

    try:
        yield start
    finally:
        work.release.set()
        for executor, thread in executors:
            executor.shutdown()
            thread.join(_WAIT)


def _poll(predicate, timeout=_WAIT):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not predicate():
        time.sleep(0.01)
    return predicate()


def _exercise(node, driver, work, spin, *, concurrent):
    """Block ``work`` and check whether the ``status`` service responds meanwhile."""
    publisher = driver.create_publisher(Empty, 'work', 10)
    client = driver.create_client(Trigger, 'status')
    spin(node, driver)
    assert client.wait_for_service(_WAIT)
    assert _poll(lambda: publisher.get_subscription_count() == 1)
    publisher.publish(Empty())
    assert work.entered.wait(_WAIT)

    answered = threading.Event()
    future = client.call_async(Trigger.Request())
    future.add_done_callback(lambda _: answered.set())
    assert answered.wait(3.0 if concurrent else 0.3) is concurrent
    work.release.set()
    assert answered.wait(3.0)
    assert future.result().success


@pytest.mark.parametrize(
    'variant,concurrent',
    [('defaults', False), ('shared', False), ('separate', True), ('reentrant', True)],
)
def test_service_progress_while_work_blocks(spin, work, namespace, variant, concurrent):
    node = _processor(_load(variant), work, namespace=namespace)
    driver = Node('driver', namespace=namespace)
    try:
        _exercise(node, driver, work, spin, concurrent=concurrent)
    finally:
        driver.destroy_node()
        node.destroy_node()


def _entity_groups(node):
    """Return the callback group of the ``work`` subscription and ``status`` service, or None while one is absent."""
    subscription = next((s for s in node.subscriptions if s.topic_name.endswith('/work')), None)
    service = next((s for s in node.services if s.service_name.endswith('/status')), None)
    return (
        None if subscription is None else subscription.callback_group,
        None if service is None else service.callback_group,
    )


def _live_entities(group):
    gc.collect()
    return [entity for entity in (reference() for reference in group.entities) if entity is not None]


def test_groups_are_created_with_the_configured_type(ros_context, work, namespace):
    node = _processor(_load('reentrant'), work, namespace=namespace)
    try:
        work_group, status_group = _entity_groups(node)
        assert isinstance(work_group, ReentrantCallbackGroup)
        assert work_group is status_group
        assert work_group is not node.default_callback_group
    finally:
        node.destroy_node()


def test_unassigned_endpoints_use_the_default_group(ros_context, work, namespace):
    node = _processor(_load('defaults'), work, namespace=namespace)
    try:
        assert _entity_groups(node) == (node.default_callback_group,) * 2
    finally:
        node.destroy_node()


def test_lifecycle_node_reuses_its_groups_on_reactivation(ros_context, work, namespace):
    node = _processor(_load('lifecycle'), work, namespace=namespace)
    try:
        assert node.trigger_configure() == TransitionCallbackReturn.SUCCESS
        assert _entity_groups(node) == (None, None)
        assert node.trigger_activate() == TransitionCallbackReturn.SUCCESS
        work_group, status_group = _entity_groups(node)
        assert isinstance(work_group, MutuallyExclusiveCallbackGroup)
        assert isinstance(status_group, MutuallyExclusiveCallbackGroup)
        assert work_group is not status_group
        assert node.default_callback_group not in (work_group, status_group)

        assert node.trigger_deactivate() == TransitionCallbackReturn.SUCCESS
        assert _entity_groups(node) == (None, None)
        assert _live_entities(work_group) == []
        assert _live_entities(status_group) == []

        assert node.trigger_activate() == TransitionCallbackReturn.SUCCESS
        assert _entity_groups(node) == (work_group, status_group)
        # A subscription also registers its QoS event handlers in the group.
        assert [type(entity) for entity in _live_entities(status_group)] == [Service]
        assert sum(isinstance(entity, Subscription) for entity in _live_entities(work_group)) == 1
    finally:
        node.destroy_node()


def test_lifecycle_node_keeps_groups_across_transitions(spin, work, namespace):
    node = _processor(_load('lifecycle'), work, namespace=namespace)
    driver = Node('driver', namespace=namespace)
    try:
        for transition in ('configure', 'activate', 'deactivate', 'cleanup', 'configure', 'activate'):
            assert getattr(node, f'trigger_{transition}')() == TransitionCallbackReturn.SUCCESS
        _exercise(node, driver, work, spin, concurrent=True)
    finally:
        driver.destroy_node()
        node.destroy_node()
