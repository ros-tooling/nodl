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
from rclpy.executors import SingleThreadedExecutor
from rclpy.lifecycle import TransitionCallbackReturn

TIMEOUT_S = 10
PYTHON_DIR = Path(__file__).resolve().parent.parent / 'python'


def load(name):
    """Import an example executable, which is not a module on the path."""
    spec = importlib.util.spec_from_file_location(f'example_{name}', PYTHON_DIR / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Infos:
    """Stands in for the logger of a node and records its info messages."""

    def __init__(self):
        self.messages = []

    def info(self, message):
        self.messages.append(message)


@pytest.fixture
def scene():
    """The backend, an active frontend and a caller, spun by one single-threaded executor."""
    os.environ['ROS_DOMAIN_ID'] = str(os.getpid() % 100 + 100)
    os.environ['ROS_AUTOMATIC_DISCOVERY_RANGE'] = 'LOCALHOST'
    os.environ.setdefault('RMW_IMPLEMENTATION', 'rmw_cyclonedds_cpp')
    rclpy.init()
    executor = SingleThreadedExecutor()
    frontend = load('frontend').Frontend()
    frontend.infos = Infos()
    frontend.get_logger = lambda: frontend.infos
    caller = rclpy.create_node('caller')
    nodes = (load('backend').Backend(), frontend, caller)
    for node in nodes:
        executor.add_node(node)
    assert TransitionCallbackReturn.SUCCESS == frontend.trigger_configure()
    assert TransitionCallbackReturn.SUCCESS == frontend.trigger_activate()

    def spin_until(predicate):
        deadline = time.monotonic() + TIMEOUT_S
        while not predicate():
            assert time.monotonic() < deadline
            executor.spin_once(timeout_sec=0.05)

    yield frontend, caller, spin_until
    executor.shutdown()
    for node in nodes:
        node.destroy_node()
    rclpy.shutdown()


def test_the_handler_answers_with_the_result_of_the_backend(scene):
    _, caller, spin_until = scene
    client = caller.create_client(AddTwoInts, '/frontend_py/add_two_ints')
    assert client.wait_for_service(timeout_sec=TIMEOUT_S)
    future = client.call_async(AddTwoInts.Request(a=2, b=3))
    spin_until(future.done)
    assert 5 == future.result().sum


def test_the_timer_call_completes(scene):
    frontend, _, spin_until = scene
    spin_until(lambda: frontend.infos.messages)
    assert 'The backend added 1 and 2 to 3' == frontend.infos.messages[0]
