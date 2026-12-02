#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
import sys

from nodl_generated.nodl_tutorial_services_without_blocking.backend_py_base import BackendPyBase

from nodl_runtime_py import run_node


class Backend(BackendPyBase):
    def on_backend_add_two_ints(self, request, response):
        response.sum = request.a + request.b
        return response


def main(args=None):
    return run_node(Backend, args=args)


if __name__ == '__main__':
    sys.exit(main())
