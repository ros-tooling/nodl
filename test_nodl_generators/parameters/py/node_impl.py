# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Concrete node that records the calls of the parameter update hook of the generated base."""

from nodl_generated.test_nodl_generators.parameters_node_base import ParametersNodeBase


class GeneratedParametersNode(ParametersNodeBase):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.updates = []
        self.hook_error = None

    def handle_parameter_update(self, params):
        self.updates.append(params.max_speed)
        if self.hook_error is not None:
            raise self.hook_error
