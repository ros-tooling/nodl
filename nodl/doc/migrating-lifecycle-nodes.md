# Migrating a handwritten lifecycle node

This page lists, in order, what to change when a handwritten lifecycle node (`rclcpp_lifecycle::LifecycleNode` or `rclpy.lifecycle.LifecycleNode`) becomes a NoDL generated lifecycle node.
The authored class keeps only the behavior specific to the node, and the generated base class creates the endpoints and manages them across the transitions.
What that management does is documented in the {doc}`nodl_runtime_cpp <_generated/packages/nodl_runtime_cpp/overview>` and {doc}`nodl_runtime_py <_generated/packages/nodl_runtime_py/overview>` pages, and this page links to them instead of repeating it.
The example is a greeter node in each language, handwritten and migrated, built and run in CI.

## Checklist

1. **Declare the interface.**
   Describe the endpoints and parameters of the node in a NoDL document, with their QoS, that includes `nodl://nodl_common_interfaces/lifecycle_node` instead of `nodl://nodl_common_interfaces/node`:

   ```{literalinclude} ../../examples/nodl_tutorials/lifecycle_migration/nodl/greeter.nodl.yaml
   :language: yaml
   ```

1. **Generate the base class.**
   Call `nodl_generate_cpp` or `nodl_generate_py`, which the {doc}`nodl_generator_cpp <_generated/packages/nodl_generator_cpp/overview>` and {doc}`nodl_generator_py <_generated/packages/nodl_generator_py/overview>` pages describe, with `nodl_generate_py()` and `nodl_cmdclass()` in `setup.py` for an `ament_python` package.
   Declare `<depend>nodl_runtime_cpp</depend>` for C++ and `<exec_depend>nodl_runtime_py</exec_depend>` for Python.
1. **Derive it and delete the endpoint setup.**
   Delete every `create_*` call and `declare_parameter` for what the document declares, implement the abstract `on_<name>` callbacks, and rename each use of an endpoint to the generated member (`pub_<name>_`, `cli_<name>_` in C++, `pub_<name>`, `cli_<name>` in Python).
   The generator pages list the members and say that they use the default callback group.
1. **Rename the transition callbacks.**
   Rename `on_configure`, `on_activate`, `on_deactivate`, `on_cleanup`, `on_shutdown` and `on_error` to `handle_configure`, `handle_activate`, and so on, and delete every call to the superclass transition, because the base class makes it.
   The `on_*` callbacks are sealed, so an override fails to compile in C++ and raises `TypeError` in Python.
   The runtime pages give the hook semantics and the order of each transition, under "State transitions".
1. **Move what relied on an incoming endpoint existing while inactive.**
   A subscription or service server created in the constructor or in `on_configure` of the handwritten node now exists only while the node is active, so code that expected messages or requests before activation, including latched messages, must move to run on activation or later.
   The runtime pages explain it under "Endpoints created on activation".
1. **Guard each client call.**
   A service or action client is a `Gated` member, so `get()` is null while the node is not active, and a call from `handle_configure`, `handle_cleanup` or a thread that outlives deactivation needs the check.
   The runtime pages explain it under "Outgoing entities handed out while active".
1. **Create timers in `handle_activate`**, and stop them in `handle_deactivate`, or in C++ hold a timer in a `Managed` member, as the migrated C++ example does.
1. **Test conformance.**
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
