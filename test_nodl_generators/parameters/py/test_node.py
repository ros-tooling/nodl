# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""End-to-end test for generated rclpy parameters."""

import pytest
import rclpy
from node_impl import GeneratedParametersNode
from rclpy.parameter import Parameter


@pytest.fixture
def ros_context():
    rclpy.init()
    try:
        yield
    finally:
        rclpy.shutdown()


@pytest.fixture
def node(ros_context):
    node = GeneratedParametersNode()
    try:
        yield node
    finally:
        node.destroy_node()


def test_generated_parameters(node):
    assert node.params_.max_speed == 1.5
    assert node.params_.robot_name == 'bot'
    assert node.params_.enabled is True


def test_hook_is_not_called_for_the_initial_values(node):
    assert node.updates == []


def test_params_are_current_after_a_set_and_an_earlier_reference_keeps_the_old_values(node):
    before = node.params_

    result = node.set_parameters([Parameter('max_speed', value=2.5)])

    assert result[0].successful
    assert node.params_.max_speed == 2.5
    assert before.max_speed == 1.5
    assert node.params_ is not before


def test_hook_is_called_once_per_set_with_the_new_value(node):
    node.set_parameters([Parameter('max_speed', value=2.5)])
    node.set_parameters([Parameter('max_speed', value=3.5)])

    assert node.updates == [2.5, 3.5]


def test_hook_is_not_called_and_params_are_unchanged_when_validation_rejects_the_set(node):
    result = node.set_parameters([Parameter('max_speed', value=-1.0)])

    assert not result[0].successful
    assert node.params_.max_speed == 1.5
    assert node.updates == []


def test_exception_from_the_hook_propagates_out_of_the_set_with_params_current(node):
    node.hook_error = RuntimeError('hook failure')

    with pytest.raises(RuntimeError, match='hook failure'):
        node.set_parameters([Parameter('max_speed', value=2.5)])

    assert node.params_.max_speed == 2.5
