# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Run the frontend on a single-threaded executor, as the guide on calling services without blocking describes."""

import importlib.util
import os
import time
from pathlib import Path

import pytest
import rclpy
from example_interfaces.srv import AddTwoInts
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import SingleThreadedExecutor
from rclpy.lifecycle import TransitionCallbackReturn
from rclpy.task import Future

TIMEOUT_S = 10
PYTHON_DIR = Path(__file__).resolve().parent.parent / 'python'


def load(name):
    """Import an example executable, which is not a module on the path."""
    spec = importlib.util.spec_from_file_location(f'example_{name}', PYTHON_DIR / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RecordingLogger:
    """Stands in for the logger of a node and records what it logs."""

    def __init__(self):
        self.records = []

    def _record(self, level):
        return lambda message, **kwargs: self.records.append((level, message))

    def __getattr__(self, level):
        return self._record(level)

    def messages(self, level):
        return [message for recorded, message in self.records if level == recorded]


class GatedBackend(rclpy.node.Node):
    """Serves add_two_ints from a coroutine that answers once the test resolves ``gate``."""

    def __init__(self):
        super().__init__('gated_backend')
        self.gate = Future()
        self.requests = 0
        # The coroutine holds its callback group while it waits, and nothing else is in it.
        self.create_service(
            AddTwoInts, '/backend/add_two_ints', self.on_add_two_ints, callback_group=ReentrantCallbackGroup()
        )

    async def on_add_two_ints(self, request, response):
        self.requests += 1
        await self.gate
        response.sum = request.a + request.b
        return response


@pytest.fixture(scope='module', autouse=True)
def ros_context():
    os.environ['ROS_DOMAIN_ID'] = str(os.getpid() % 100 + 100)
    os.environ['ROS_AUTOMATIC_DISCOVERY_RANGE'] = 'LOCALHOST'
    os.environ.setdefault('RMW_IMPLEMENTATION', 'rmw_cyclonedds_cpp')
    rclpy.init()
    yield
    rclpy.shutdown()


class Scene:
    """A frontend and a caller on one single-threaded executor."""

    def __init__(self, backend):
        self.executor = SingleThreadedExecutor()
        self.backend = backend
        self.frontend = load('frontend').Frontend()
        self.frontend.logger = RecordingLogger()
        self.frontend.get_logger = lambda: self.frontend.logger
        self.caller = rclpy.create_node('caller')
        self.client = self.caller.create_client(AddTwoInts, '/frontend_py/add_two_ints')
        for node in (self.backend, self.frontend, self.caller):
            self.executor.add_node(node)
        assert TransitionCallbackReturn.SUCCESS == self.frontend.trigger_configure()
        assert TransitionCallbackReturn.SUCCESS == self.frontend.trigger_activate()

    def close(self):
        self.executor.shutdown()
        for node in (self.frontend, self.caller, self.backend):
            node.destroy_node()

    def spin_until(self, predicate, timeout_s=TIMEOUT_S):
        """Spin until ``predicate`` holds, and return whether it did within ``timeout_s``."""
        deadline = time.monotonic() + timeout_s
        while not predicate():
            if time.monotonic() > deadline:
                return False
            self.executor.spin_once(timeout_sec=0.05)
        return True

    def call(self, a, b):
        assert self.client.wait_for_service(timeout_sec=TIMEOUT_S)
        return self.client.call_async(AddTwoInts.Request(a=a, b=b))


@pytest.fixture
def scene(request):
    scene = Scene(request.param())
    yield scene
    scene.close()


with_backend = pytest.mark.parametrize('scene', [lambda: load('backend').Backend()], indirect=True)
with_gated_backend = pytest.mark.parametrize('scene', [GatedBackend], indirect=True)


@with_backend
def test_the_handler_answers_with_the_result_of_the_backend(scene):
    future = scene.call(2, 3)
    assert scene.spin_until(future.done)
    assert 5 == future.result().sum


@with_backend
def test_the_timer_call_completes(scene):
    assert scene.spin_until(lambda: scene.frontend.logger.messages('info'))
    assert ['The backend added 1 and 2 to 3'] == scene.frontend.logger.messages('info')[:1]


@with_gated_backend
def test_a_request_pending_at_deactivation_gets_no_response_and_the_node_keeps_running(scene):
    future = scene.call(2, 3)
    assert scene.spin_until(lambda: scene.backend.requests > 0)
    assert TransitionCallbackReturn.SUCCESS == scene.frontend.trigger_deactivate()

    scene.backend.gate.set_result(None)
    assert scene.spin_until(lambda: scene.frontend.logger.messages('warning'))
    assert not scene.spin_until(future.done, timeout_s=1.0)
    assert 1 == len(scene.frontend.logger.messages('warning'))
    assert ["Dropped the response of service '/frontend_py/add_two_ints', the service no longer exists"] == (
        scene.frontend.logger.messages('warning')
    )

    assert TransitionCallbackReturn.SUCCESS == scene.frontend.trigger_activate()
    future = scene.call(4, 5)
    assert scene.spin_until(future.done)
    assert 9 == future.result().sum
