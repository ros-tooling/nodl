# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
from collections.abc import Mapping, Sequence

import jinja2

from nodl_generator_common.callback_groups import CallbackGroups, group_assignments
from nodl_generator_common.generated_file import GeneratedFile
from nodl_generator_common.naming import to_member_name, validate_generated_names
from nodl_generator_cpp.include_prefix import prefixed
from nodl_generator_cpp.ros_to_cpp import (
    qos_to_cpp,
    ros_type_to_cpp,
    ros_type_to_header,
    to_class_name,
    to_node_name,
)
from nodl_schema.models import ActionEndpoint, ServiceEndpoint, TopicEndpoint

# ---------------------------------------------------------------------------
# Jinja2 environment (lazy singleton)
# ---------------------------------------------------------------------------

_env_cache: jinja2.Environment | None = None


def _get_env() -> jinja2.Environment:
    global _env_cache
    if _env_cache is None:
        _env_cache = jinja2.Environment(
            loader=jinja2.PackageLoader('nodl_generator_cpp', 'templates'),
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
            undefined=jinja2.StrictUndefined,
        )
    return _env_cache


# ---------------------------------------------------------------------------
# Context builder
# ---------------------------------------------------------------------------


def _build_template_context(
    target_name: str,
    base_class: str,
    base_header: str,
    publishers: list[TopicEndpoint],
    subscriptions: list[TopicEndpoint],
    service_servers: list[ServiceEndpoint],
    service_clients: list[ServiceEndpoint],
    action_servers: list[ActionEndpoint],
    action_clients: list[ActionEndpoint],
    has_parameters: bool = False,
    *,
    include_prefix: str | None = None,
    namespace: str | None = None,
    publisher_class: str,
    lifecycle: bool = False,
    callback_groups: CallbackGroups | None = None,
    callback_group_types: Mapping[str, str] | None = None,
    deferred_service_servers: Sequence[str] = (),
) -> dict:
    """Build the flat context dict consumed by the Jinja2 templates.

    All ROS-domain values are pre-converted to C++ strings so the
    templates contain no conversion logic.
    """
    has_actions = bool(action_servers or action_clients)
    group_types = callback_group_types or {}
    assignments = {
        category: {endpoint: f'nodl_callback_group_{name}_' for endpoint, name in endpoints.items()}
        for category, endpoints in group_assignments(callback_groups or {}).items()
    }

    # -- Collect includes (sorted, deduped) --
    headers: set[str] = {base_header}
    if has_actions:
        headers.add('rclcpp_action/rclcpp_action.hpp')
    if lifecycle and (subscriptions or service_servers):
        headers.add('nodl_runtime_cpp/managed.hpp')
    if lifecycle and (service_clients or action_clients):
        headers.add('nodl_runtime_cpp/gated.hpp')

    type_sources: list[str] = (
        [e.type for e in publishers]
        + [e.type for e in subscriptions]
        + [e.type for e in service_servers]
        + [e.type for e in service_clients]
        + [e.type for e in action_servers]
        + [e.type for e in action_clients]
    )
    if deferred_service_servers:
        headers.add('nodl_runtime_cpp/responder.hpp')
    for ros_type in type_sources:
        headers.add(ros_type_to_header(ros_type))

    context = {
        'target_name': target_name,
        'node_name': to_node_name(target_name),
        'class_name': to_class_name(target_name),
        'callback_groups': [
            {
                'member': f'nodl_callback_group_{name}_',
                'type': 'MutuallyExclusive' if 'MUTUALLY_EXCLUSIVE' == group_type else 'Reentrant',
            }
            for name, group_type in sorted(group_types.items())
        ],
        'base_class': base_class,
        'includes': sorted(headers),
        'publishers': [
            {
                'name': e.name,
                'cpp_type': ros_type_to_cpp(e.type),
                'member': f'pub_{to_member_name(e.name, e.alias)}_',
                'qos': qos_to_cpp(e.qos),
            }
            for e in publishers
        ],
        'subscriptions': [
            {
                'name': e.name,
                'cpp_type': ros_type_to_cpp(e.type),
                'member': f'sub_{to_member_name(e.name, e.alias)}_',
                'callback': f'on_{to_member_name(e.name, e.alias)}',
                'qos': qos_to_cpp(e.qos),
                'callback_group': assignments.get('subscriptions', {}).get(e.name),
            }
            for e in subscriptions
        ],
        'service_servers': [
            {
                'name': e.name,
                'cpp_type': ros_type_to_cpp(e.type),
                'member': f'srv_{to_member_name(e.name, e.alias)}_',
                'callback': f'on_{to_member_name(e.name, e.alias)}',
                'callback_group': assignments.get('service_servers', {}).get(e.name),
                'deferred': e.name in deferred_service_servers,
            }
            for e in service_servers
        ],
        'service_clients': [
            {
                'name': e.name,
                'cpp_type': ros_type_to_cpp(e.type),
                'member': f'cli_{to_member_name(e.name, e.alias)}_',
                'callback_group': assignments.get('service_clients', {}).get(e.name),
            }
            for e in service_clients
        ],
        'action_servers': [
            {
                'name': e.name,
                'cpp_type': ros_type_to_cpp(e.type),
                'member': f'action_srv_{to_member_name(e.name, e.alias)}_',
                'callback_prefix': f'on_{to_member_name(e.name, e.alias)}',
                'callback_group': assignments.get('action_servers', {}).get(e.name),
            }
            for e in action_servers
        ],
        'action_clients': [
            {
                'name': e.name,
                'cpp_type': ros_type_to_cpp(e.type),
                'member': f'action_cli_{to_member_name(e.name, e.alias)}_',
                'callback_group': assignments.get('action_clients', {}).get(e.name),
            }
            for e in action_clients
        ],
        'has_parameters': has_parameters,
        'header_include': prefixed(include_prefix, f'{target_name}.hpp'),
        'parameters_include': prefixed(include_prefix, f'{target_name}_parameters.hpp'),
        'namespace': namespace,
        'publisher_class': publisher_class,
        'lifecycle': lifecycle,
    }

    names: list[str] = []
    for kind in (
        'publishers',
        'subscriptions',
        'service_servers',
        'service_clients',
        'action_servers',
        'action_clients',
    ):
        for endpoint in context[kind]:
            names.append(endpoint['member'])
    endpoints = publishers + subscriptions + service_servers + service_clients + action_servers + action_clients
    if any(e.alias is not None and ('__' in e.alias or e.alias.endswith('_')) for e in endpoints):
        raise ValueError('generated endpoint names must not contain C++ reserved double underscores')
    validate_generated_names(names)
    return context


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def render_templates(
    target_name: str,
    base_class: str,
    base_header: str,
    publishers: list[TopicEndpoint],
    subscriptions: list[TopicEndpoint],
    service_servers: list[ServiceEndpoint],
    service_clients: list[ServiceEndpoint],
    action_servers: list[ActionEndpoint],
    action_clients: list[ActionEndpoint],
    has_parameters: bool = False,
    *,
    include_prefix: str | None = None,
    namespace: str | None = None,
    publisher_class: str,
    lifecycle: bool = False,
    callback_groups: CallbackGroups | None = None,
    callback_group_types: Mapping[str, str] | None = None,
    deferred_service_servers: Sequence[str] = (),
) -> list[GeneratedFile]:
    """Render C++ header and source files from pre-filtered entities.

    Builds a template context, renders the Jinja2 templates, and returns
    the generated files.
    When *include_prefix* is given, the header is placed under that prefix and the source includes it from there.
    When *namespace* is set, the class and its constructor are declared inside it,
    and the parameter structs are expected under ``<namespace>::<target_name>``,
    which the class reaches as ``<target_name>::``.
    Publisher members are declared as ``<publisher_class><MessageT>::SharedPtr``.
    When *lifecycle* is true, every subscription and service server is a ``nodl_runtime_cpp::Managed`` member
    that the constructor initializes, so it is created at activation,
    and every service client and action client is a ``nodl_runtime_cpp::Gated`` member
    that the constructor initializes, so it is handed out only while the node is active.
    *callback_groups* maps each group name to its endpoint names by category,
    and *callback_group_types* maps each group name to its ``MUTUALLY_EXCLUSIVE`` or ``REENTRANT`` type.
    A service server in *deferred_service_servers* binds its callback to a ``nodl_runtime_cpp::Responder`` instead of a response,
    and in a lifecycle node its responders are closed when the node deactivates.
    """
    ctx = _build_template_context(
        target_name,
        base_class,
        base_header,
        publishers,
        subscriptions,
        service_servers,
        service_clients,
        action_servers,
        action_clients,
        has_parameters,
        include_prefix=include_prefix,
        namespace=namespace,
        publisher_class=publisher_class,
        lifecycle=lifecycle,
        callback_groups=callback_groups,
        callback_group_types=callback_group_types,
        deferred_service_servers=deferred_service_servers,
    )

    env = _get_env()
    hpp = env.get_template('node.hpp.j2').render(ctx)
    cpp = env.get_template('node.cpp.j2').render(ctx)

    return [
        GeneratedFile(filename=prefixed(include_prefix, f'{target_name}.hpp'), content=hpp),
        GeneratedFile(filename=f'{target_name}.cpp', content=cpp),
    ]
