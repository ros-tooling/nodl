# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Destroying a service server that an ``async def`` handler may still answer."""

from rclpy.node import Node
from rclpy.service import Service


def destroy_service(node: Node, service: Service) -> bool:
    """Destroy ``service``, and turn a response sent to it afterwards into a logged warning.

    ``rclpy`` sends the response of an ``async def`` handler after its coroutine returns, and raises ``InvalidHandle`` out of ``spin`` when the service is gone by then.
    The response is dropped and the node logs one warning that names the service by its resolved name.

    :param node: The node that owns the service.
    :param service: The service to destroy.
    :return: The result of ``Node.destroy_service``.
    """
    name = node.resolve_service_name(service.srv_name)

    def drop_response(response: object, header: object) -> None:
        node.get_logger().warning(f"Dropped the response of service '{name}', the service no longer exists")

    # The executor calls send_response on this instance, so an instance attribute takes precedence over the method.
    service.send_response = drop_response  # type: ignore[method-assign]
    return node.destroy_service(service)
