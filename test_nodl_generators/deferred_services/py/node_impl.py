# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Concrete lifecycle node whose service handler answers with the reply of a client call."""

from nodl_generated.test_nodl_generators.deferred_services_node_base import DeferredServicesNodeBase


class DeferredServicesNode(DeferredServicesNodeBase):
    async def on_add_two_ints(self, request, response):
        reply = await self.cli_backend_add_two_ints.get().call_async(request)
        response.sum = reply.sum
        return response
