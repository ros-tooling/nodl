# Migrating a handwritten lifecycle node

This page lists, in order, what to change when a handwritten lifecycle node (`rclcpp_lifecycle::LifecycleNode` or `rclpy.lifecycle.LifecycleNode`) becomes a NoDL generated lifecycle node.
The authored class keeps only the behavior specific to the node, and the generated base class creates the endpoints and manages them across the transitions.
What that management does is documented in the {doc}`nodl_runtime_cpp <_generated/packages/nodl_runtime_cpp/overview>` and {doc}`nodl_runtime_py <_generated/packages/nodl_runtime_py/overview>` pages, and this page links to them instead of repeating it.
The example is a greeter node in each language, handwritten and migrated, built and run in CI.

## Checklist

Choose C++ or Python in any language tab. The browser remembers that choice for the other tabs on this page.

### 1. Declare the interface

Describe the endpoints and parameters of the node in a NoDL document, with their QoS, that includes `nodl://nodl_common_interfaces/lifecycle_node` instead of `nodl://nodl_common_interfaces/node`:

```{literalinclude} ../../examples/nodl_tutorials/lifecycle_migration/nodl/greeter.nodl.yaml
:language: yaml
```

### 2. Generate the base class

::::{tabs}
:::{group-tab} C++
Call `nodl_generate_cpp`, as the {doc}`nodl_generator_cpp <_generated/packages/nodl_generator_cpp/overview>` page describes, and declare `<depend>nodl_runtime_cpp</depend>`.
:::
:::{group-tab} Python
Call `nodl_generate_py`, as the {doc}`nodl_generator_py <_generated/packages/nodl_generator_py/overview>` page describes, and declare `<exec_depend>nodl_runtime_py</exec_depend>`.
An `ament_python` package calls `nodl_generate_py()` and `nodl_cmdclass()` in `setup.py` instead.
:::
::::

### 3. Derive it, delete the endpoint setup and rename the callbacks

Delete every `create_*` call and `declare_parameter` for what the document declares, and implement the abstract `on_<name>` callbacks.
Rename `on_configure`, `on_activate`, `on_deactivate`, `on_cleanup`, `on_shutdown` and `on_error` to `handle_configure`, `handle_activate`, and so on.
Delete every call to the superclass transition, because the base class makes it.
The runtime pages give the hook semantics and the order of each transition, under "State transitions".

::::{tabs}
:::{group-tab} C++
Use the members `pub_<name>_`, `cli_<name>_` and `action_cli_<name>_`.
The `on_*` callbacks are `final`, so an override does not compile.
:::
:::{group-tab} Python
Use the members `pub_<name>`, `cli_<name>` and `action_cli_<name>`.
The `on_*` callbacks are sealed, so an override raises `TypeError` when the class is defined.
:::
::::

### 4. Move what relied on an incoming endpoint existing while inactive

A subscription or service server created in the constructor or in `on_configure` of the handwritten node now exists only while the node is active.
Code that expected messages or requests before activation, including latched messages, must move to run on activation or later.
The runtime pages explain it under "Endpoints created on activation".

### 5. Guard client calls and create timers in `handle_activate`

A service or action client is a `Gated` member, so `get()` is null while the node is not active, as in a call from `handle_configure`, `handle_cleanup` or a thread that outlives deactivation.
The runtime pages explain it under "Outgoing entities handed out while active".
Stop timers in `handle_deactivate`.
A service handler that waits for a reply from a client, and what happens to it when the node deactivates, are covered in {doc}`calling-services-without-blocking`.

::::{tabs}
:::{group-tab} C++
Write `if (auto client = cli_notify_.get()) { ... }`.
A timer can be a `Managed` member instead, as in the migrated example.
:::
:::{group-tab} Python
Write `if (client := self.cli_notify.get()) is not None: ...`.
Destroy a timer with `destroy_timer`, because dropping the reference does not destroy it.
:::
::::

### 6. Test conformance

`nodl_add_conformance_test` configures and activates a node whose document includes the lifecycle node, so the endpoints created on activation are present when it compares the node with the document.
The {doc}`ros2nodl conformance guide <_generated/packages/ros2nodl/conformance>` has the arguments.

Action servers of a lifecycle node are not managed yet, so leave them as they are (see the generator pages).

## Example

The handwritten node creates its subscription in `on_configure` and its timer in `on_activate`, and calls the superclass in each callback.
The migrated node implements the callback of its subscription and the hooks, and calls the client only where it is handed out.
A Python node started with `nodl_runtime_py.run_node(Greeter)` is configured and activated after construction, and these examples use `rclpy.spin` so that a test can drive the transitions.

::::{tabs}
:::{group-tab} C++

Handwritten:

```{literalinclude} ../../examples/nodl_tutorials/lifecycle_migration/cpp/handwritten_greeter.cpp
:language: cpp
:start-at: class Greeter
```

Migrated:

```{literalinclude} ../../examples/nodl_tutorials/lifecycle_migration/cpp/greeter.cpp
:language: cpp
:start-at: class Greeter
```

:::

:::{group-tab} Python

Handwritten:

```{literalinclude} ../../examples/nodl_tutorials/lifecycle_migration/python/handwritten_greeter.py
:language: python
:start-at: class Greeter
:end-before: def main
```

Migrated:

```{literalinclude} ../../examples/nodl_tutorials/lifecycle_migration/python/greeter.py
:language: python
:start-at: class Greeter
:end-before: def main
```

:::
::::

The package builds all four nodes and registers the conformance tests of the migrated ones:

```{literalinclude} ../../examples/nodl_tutorials/lifecycle_migration/CMakeLists.txt
:language: cmake
:start-at: nodl_generate_cpp
:end-at: RENAME greeter_py)
```

```{literalinclude} ../../examples/nodl_tutorials/lifecycle_migration/CMakeLists.txt
:language: cmake
:dedent: 2
:start-at: nodl_add_conformance_test(greeter_cpp_conformance
:end-at: NODL_FILE nodl/greeter.nodl.yaml)
```

Run `colcon test --packages-select <package>`, then `colcon test-result --verbose`.
