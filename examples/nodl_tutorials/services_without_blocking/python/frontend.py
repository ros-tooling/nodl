#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
import sys

from example_interfaces.srv import AddTwoInts
from nodl_generated.nodl_tutorial_services_without_blocking.frontend_py_base import FrontendPyBase
from rclpy.lifecycle import TransitionCallbackReturn

from nodl_runtime_py import run_node


class Frontend(FrontendPyBase):
    def __init__(self):
        super().__init__()
        self.timer = None

    # The handler is a coroutine, so the executor runs other callbacks while it waits for the backend.
    async def on_add_two_ints(self, request, response):
        client = self.cli_backend_add_two_ints.get()
        if client is None:
            return response
        reply = await client.call_async(request)
        response.sum = reply.sum
        return response

    def handle_activate(self, state):
        self.timer = self.create_timer(0.5, self.on_timer)
        return TransitionCallbackReturn.SUCCESS

    def handle_deactivate(self, state):
        self.destroy_timer(self.timer)
        self.timer = None
        return TransitionCallbackReturn.SUCCESS

    # A callback that is not a coroutine, such as a timer callback, chains the rest of its work onto the future of the call.
    def on_timer(self):
        if (client := self.cli_backend_add_two_ints.get()) is not None:
            client.call_async(AddTwoInts.Request(a=1, b=2)).add_done_callback(self.on_timer_reply)

    def on_timer_reply(self, future):
        self.get_logger().info(f'The backend added 1 and 2 to {future.result().sum}')


def main(args=None):
    return run_node(Frontend, args=args)


if __name__ == '__main__':
    sys.exit(main())
