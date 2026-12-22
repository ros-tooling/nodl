# nodl_generator_cpp

`nodl_generator_cpp` generates a C++ abstract base class from a NoDL document.
The generated class inherits from the appropriate node type (determined by includes), creates all endpoint handles
in its constructor, and exposes pure-virtual callbacks for inbound endpoints.
You subclass it and write only business logic.

Generated files are never edited by hand — they are regenerated whenever the `.nodl.yaml` changes.
This is the same generate-always pattern used by `rosidl_generator_cpp`.

For what a NoDL document declares, see {external+nodl:doc}`concepts`.
This package implements the specification-to-node workflow (code generation): a NoDL document is the source of truth that makes a node's interface
exist.

## CMake integration

The `nodl_generate_cpp()` CMake macro is the primary user-facing API.
Three lines in your `CMakeLists.txt` are the entire integration surface:

```cmake
find_package(nodl_generator_cpp REQUIRED)

nodl_generate_cpp(my_node_base nodl/my_node.nodl.yaml)

add_executable(my_node src/my_node.cpp)
target_link_libraries(my_node PRIVATE my_node_base)
```

### What the macro does

`nodl_generate_cpp(TARGET [SHARED|STATIC] [EXPORT] [NO_INDEX] [RESOURCE_NAME name] NODL_FILE)` creates a library target named `TARGET` that you link against.
The library is SHARED unless you pass `STATIC`, as in `nodl_generate_cpp(my_node_base STATIC nodl/my_node.nodl.yaml)`.
It handles everything:

| Step | When | What happens |
|---|---|---|
| Dependency discovery | Configure time | Reads the NoDL document to find its source files, its ROS package dependencies, and the files the generator will produce. |
| `find_package` | Configure time | Automatically calls `find_package` for every ROS dependency (message, service, action, and base-class packages). |
| Reconfigure on change | Configure time | A change to the NoDL file or any of its includes triggers a reconfigure. |
| Code generation | Build time | Runs the generator, only when an input file has changed. |
| Library creation | Build time | Compiles the generated code into a SHARED or STATIC library with position-independent code, and adds the output directory to the include path. |
| ROS linking | Build time | Links all ROS dependencies of the document. |
| Parameter code | Build time | When the document has parameters, links the libraries that the generated parameter header needs. |
| Install | Install time | Installs a SHARED library to `lib` (`bin` for Windows DLLs) so executables find it at runtime. A STATIC library is only installed with `EXPORT`. |
| Index registration | Install time | Registers the full NoDL document with the ament index under `RESOURCE_NAME`, which defaults to the target name. `NO_INDEX` skips this step. |
| Export | Install time | Only with `EXPORT`. Installs the generated headers (including `<target>_parameters.hpp`) to `include/<package>/<package>/` and exports the library as `<package>::TARGET`. The generated `.cpp` and the parameter YAML are not installed. |

### Arguments

| Argument | Description |
|---|---|
| `TARGET` | Name of the library target to create. Used verbatim as the C++ class name (PascalCased) and for all generated filenames, so a `<node>_base` target yields a `<Node>Base` class. A single trailing `_base` is stripped to form the runtime node name (`<node>_base` runs as `<node>`). |
| `SHARED` / `STATIC` | Optional library type. Without either, the type follows `BUILD_SHARED_LIBS` like `add_library`, and the library is STATIC unless the package sets it, for example with `option(BUILD_SHARED_LIBS "Build shared libraries" ON)`, or finds `ament_cmake_ros`, which enables it. `SHARED` or `STATIC` overrides it. The type does not affect the export. Installed SHARED libraries go to `lib`, which is on the library path of a sourced workspace, and exported STATIC archives go to `lib` too. The library file is named after `<PROJECT_NAME>_<TARGET>`, for example `lib<PROJECT_NAME>_<TARGET>.so`, to avoid collisions between packages, while the CMake target name stays `TARGET`. A target that already starts with the package name gets it twice, so target `my_pkg_base` in project `my_pkg` produces `libmy_pkg_my_pkg_base.so`. Both are built with position-independent code, so a STATIC library can still be linked into a SHARED library such as an `rclcpp_components` plugin. Giving both is an error. |
| `EXPORT` | Optional. Install the headers and export the library to other packages. Without it the library is private to the package. A private SHARED library is still installed to `lib`, because executables need it at runtime, but its headers are not installed. A private STATIC library is not installed at all, because an archive has no runtime role. |
| `NO_INDEX` | Optional. Do not register the document with the ament index. Giving `RESOURCE_NAME` together with it is an error. |
| `RESOURCE_NAME` | Optional. Name to register the document under. The default is `TARGET`. |
| `NODL_FILE` | Path to the `.nodl.yaml` file, relative to `CMAKE_CURRENT_SOURCE_DIR`. |

### Index registration

`nodl_generate_cpp()` registers its document with the ament index, so the node's interface is discoverable as `nodl://<package>/<name>`, where the name is the target name unless `RESOURCE_NAME` overrides it.
The full document is registered as written, including its `codegen` block.

```cmake
nodl_generate_cpp(my_node_base nodl/my_node.nodl.yaml)
```

This registers the document as `my_node_base`.
Renaming the target renames the registered resource, unless `RESOURCE_NAME` is set.
Pass `RESOURCE_NAME` to register under a different name:

```cmake
nodl_generate_cpp(my_node_base RESOURCE_NAME my_node nodl/my_node.nodl.yaml)
```

Pass `NO_INDEX` for a document that should not be registered:

```cmake
nodl_generate_cpp(my_node_base NO_INDEX nodl/my_node.nodl.yaml)
```

Giving `RESOURCE_NAME` together with `NO_INDEX` is an error, because the name has no effect.
Registration does not depend on the library type or on `EXPORT`.

Each resource name and each document file can be registered once per package.
Two calls that generate from the same document need `NO_INDEX` on all but one of them.

Every `local://` include of the document must be registered in the same package with `ament_nodl_register()`, or configuration fails.
A package that registers its public contract and generates from a composition document that includes it with `local://` therefore registers both, under different names.
The basics tutorial does this, with the contract as `talker` and the generator input as `talker_cpp`.
`find_package(nodl_generator_cpp)` also makes `ament_nodl_register()` available.

(using-a-generated-target)=

### Using a generated library target from another package

A library is private to its package unless you pass `EXPORT`, which works for both library types:

```cmake
nodl_generate_cpp(my_node_base EXPORT nodl/my_node.nodl.yaml)
```

Downstream packages can then use the target.
They add the exporting package as a dependency in `package.xml`, then link the exported target:

```cmake
find_package(my_package REQUIRED)

add_library(downstream_library SHARED src/downstream_library.cpp)
target_link_libraries(downstream_library PRIVATE my_package::my_node_base)
```

```cpp
#include "my_package/my_node_base.hpp"
```

The exported target automatically carries its ROS dependencies such as `rclcpp` and messages.

The exporting package declares `nodl_generator_cpp` as a `<buildtool_export_depend>`, and the ROS dependencies of its documents as `<depend>` (or `<build_export_depend>`):

```xml
<buildtool_export_depend>nodl_generator_cpp</buildtool_export_depend>
<depend>rclcpp</depend>
<depend>std_msgs</depend>
```

A missing `<depend>` does not break workspace builds, but it breaks rosdep and binary installs.

With `EXPORT`, call `nodl_generate_cpp()` before `ament_package()` in the same `CMakeLists.txt` as `ament_package()`, not inside a function or subdirectory.
Doing so will raise an error, so turn a wrapper function into a macro.
A package can export several libraries, and each is available as `<package>::<TARGET>`.
If the package calls `ament_export_targets()` itself with a custom `NAMESPACE`, that namespace also applies to the generated targets.
A STATIC library linked into several SHARED libraries that are loaded into one process gives each of them its own copy of the class and parameter code.
The `test_nodl_generators_downstream` package in the repository is a tested example of this workflow.

### Including the generated header

The macro passes `--include-prefix ${PROJECT_NAME}`, so headers are generated under a directory named after your package.
Consumers include them by the package-scoped path, following the ROS convention:

```cpp
#include "my_package/my_node_base.hpp"
```

Linking against `TARGET` adds the output directory to your include path, so the include resolves with no further setup.
The prefix is always the project name and cannot be overridden from the macro.
An existing build directory may still hold a stale flat header from older versions, so do a clean build to catch leftover flat includes.

### Rebuild behavior

Every file in the NoDL include tree — the root document and all transitive includes — is a configure-time dependency.
A change to any of them triggers a CMake reconfigure, which re-evaluates the dependency information and reruns
code generation.
Subsequent builds skip generation entirely until a source file changes.

### Cross-distro compatibility

The macro works across all supported ROS distributions.
It handles the differences in dependency target names between distributions, so the same `CMakeLists.txt` works on all of them.

## Prerequisites

The generator requires that a nodl document includes exactly one spec with a codegen class type `BASE_CLASS`.

The `nodl_common_interfaces` package provides shared NoDL descriptions for the standard node and lifecycle-node base types.
Their `codegen.cpp` metadata selects `rclcpp::Node` or `nodl_runtime_cpp::LifecycleNode` as the `BASE_CLASS`.
They are registered as `nodl://nodl_common_interfaces/node` and `nodl://nodl_common_interfaces/lifecycle_node`.
`nodl_generator_cpp` depends on `nodl_common_interfaces`, so a package that generates code does not have to explicitly declare it.

## Generated files

The generator produces up to four files, depending on the document's contents.
Paths are relative to the output directory, and `<prefix>` is the `--include-prefix` value (the package name when using the CMake macro).
Without a prefix, the headers are written to the output directory itself.

| File | Always | Contents |
|---|---|---|
| `<prefix>/<target>.hpp` | Yes | Abstract base class header. |
| `<target>.cpp` | Yes | Constructor implementation that creates all handles. It includes `<prefix>/<target>.hpp`. |
| `<target>_parameters.yaml` | If parameters | Parameter YAML, converted from NoDL parameters and used as the input of the parameter header generator. |
| `<prefix>/<target>_parameters.hpp` | If parameters | C++ parameter header, generated from the YAML above. Its exact contents are produced by the parameter header generator and vary with the installed dependency version, so golden tests assert only that it is generated (existence-only), while byte-comparing the `<target>_parameters.yaml` input we own. |

When using the CMake macro, a `<target>_deps.cmake` file is also written at configure time,
containing the NoDL source paths, ROS package dependencies, and generated file list (with the prefixed header paths).

## Example

Given this NoDL input:

```yaml
nodl_version: 2

include:
  - ref: nodl://nodl_common_interfaces/node

publishers:
  - name: status
    type: std_msgs/msg/String
    qos:
      history: KEEP_LAST
      depth: 10
      reliability: RELIABLE

subscriptions:
  - name: cmd_vel
    type: geometry_msgs/msg/Twist
    qos:
      history: KEEP_LAST
      depth: 1
      reliability: BEST_EFFORT
```

And this `CMakeLists.txt`, in a package named `my_package`:

```cmake
cmake_minimum_required(VERSION 3.22)
project(my_package)

find_package(ament_cmake REQUIRED)
find_package(nodl_generator_cpp REQUIRED)

nodl_generate_cpp(my_node_base nodl/my_node.nodl.yaml)

add_executable(my_node_exe src/my_node.cpp)
target_link_libraries(my_node_exe PRIVATE my_node_base)

ament_package()
```

The generator produces this header, written to `my_package/my_node_base.hpp` in the output directory:

```cpp
// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#pragma once

#include <memory>

#include <geometry_msgs/msg/twist.hpp>
#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/string.hpp>

class MyNodeBase : public rclcpp::Node
{
public:
  explicit MyNodeBase(const rclcpp::NodeOptions & options = rclcpp::NodeOptions{});

  virtual ~MyNodeBase() = default;

protected:

  // --- Publishers ---
  rclcpp::Publisher<std_msgs::msg::String>::SharedPtr pub_status_;

  // --- Subscription callbacks ---
  virtual void on_cmd_vel(geometry_msgs::msg::Twist::ConstSharedPtr msg) = 0;

private:

  // --- Subscriptions ---
  rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr sub_cmd_vel_;
};
```

And this source file, written to `my_node_base.cpp`:

```cpp
// GENERATED FILE — do not edit. Regenerated from NoDL by nodl_generator_cpp.
#include "my_package/my_node_base.hpp"

MyNodeBase::MyNodeBase(const rclcpp::NodeOptions & options)
: rclcpp::Node("my_node", options)
{

  // Create publishers
  pub_status_ = this->create_publisher<std_msgs::msg::String>("status", rclcpp::QoS(10).reliable());

  // Create subscriptions
  sub_cmd_vel_ = this->create_subscription<geometry_msgs::msg::Twist>(
    "cmd_vel",
    rclcpp::QoS(1).best_effort(),
    [this](geometry_msgs::msg::Twist::ConstSharedPtr msg) {
      this->on_cmd_vel(msg);
    });
}
```

The user subclasses `MyNodeBase` and implements `on_cmd_vel()`:

```cpp
#include "my_package/my_node_base.hpp"

class MyNode : public MyNodeBase
{
  void on_cmd_vel(geometry_msgs::msg::Twist::ConstSharedPtr msg) override
  {
    // Business logic here
  }
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<MyNode>());
  rclcpp::shutdown();
}
```

To pair messages from two subscriptions by timestamp, see {guide}`Using message filters with generated C++ subscriptions <using-message-filters>`.

## Generated class layout

The generated class uses visibility to separate concerns:

| Visibility | What | Naming | Why |
|---|---|---|---|
| **Protected** | Publishers | `pub_<name>_` | Subclass needs `publish()`. |
| **Protected** | Service clients | `cli_<name>_` | Subclass needs `async_send_request()`. |
| **Protected** | Action clients | `action_cli_<name>_` | Subclass needs `async_send_goal()`. |
| **Protected** | Parameter listener & snapshot accessor | `param_listener_`, `params()` | Subclass reads the current parameters. |
| **Private** | Parameter snapshot | `params_`, `params_mutex_` | Wiring only, read through `params()`. |
| **Protected, pure-virtual** | Subscription callbacks | `on_<name>(msg)` | Subclass implements business logic. |
| **Protected, pure-virtual** | Service server callbacks | `on_<name>(request, response)`, or `on_<name>(request, responder)` for a deferred service | Subclass implements business logic. |
| **Protected, pure-virtual** | Action server callbacks | `on_<name>_goal()`, `on_<name>_cancel()`, `on_<name>_accepted()` | Subclass implements business logic. |
| **Private** | Subscription handles | `sub_<name>_` | Wiring only — subclass has no reason to touch these. |
| **Private** | Service server handles | `srv_<name>_` | Wiring only. |
| **Private** | Action server handles | `action_srv_<name>_` | Wiring only. |

Entity names are sanitised for use as C++ identifiers: leading `~/` or `/` is stripped, remaining `/` becomes `_`.
The generated endpoints use the default callback group of the node, and a NoDL document has no field for another group.

## Base class and includes

When generating a node, the generator walks the NoDL document tree to find a `BASE_CLASS` role document.
The metadata there informs which base class (`rclcpp::Node`, `nodl_runtime_cpp::LifecycleNode`, or a custom class) this node implementation inherits from.

Included documents' roles inform the generator what entities need to be generated, and which do not.
For example, the base class already provides its interface, so those endpoints should not be created by the generator.

### The `codegen.cpp` metadata

A NoDL document can carry a `codegen.cpp` field describing how it takes part in C++ generation, selected by its `role`:

| Role | Valid on | Fields | Meaning |
|---|---|---|---|
| `BASE_CLASS` | Included documents | `class`, `header` (both required), `publisher_type` and `lifecycle` (optional) | The document is implemented by a C++ base class that the generated class inherits from. |
| `NO_GENERATE` | Included documents | none | The document has an existing implementation but does not provide the generated class's base. |
| `NODE` | The root document | `namespace`, `callback_groups`, `deferred_service_servers` (optional) | The document is the one being generated. |

The schema for this field is defined in {repo}`nodl_generator_cpp/nodl_generator_cpp/schemas/codegen_cpp.schema.yaml`
and validated by `nodl_generator_cpp`, not `nodl_schema`.

For example, `nodl://nodl_common_interfaces/node` declares itself as a C++ base-class provider:

```yaml
# nodl://nodl_common_interfaces/node
nodl_version: 2
codegen:
  cpp:
    role: BASE_CLASS
    class: rclcpp::Node
    header: rclcpp/rclcpp.hpp

publishers:
  - name: /rosout
    type: rcl_interfaces/msg/Log
    qos: {history: KEEP_LAST, depth: 1, reliability: RELIABLE}
# ... /parameter_events, parameter services, use_sim_time, etc.
```

A consumer simply includes it — no codegen metadata of its own is needed:

```yaml
# my_node.nodl.yaml
nodl_version: 2
include:
  - ref: nodl://nodl_common_interfaces/node
publishers:
  - name: /status
    type: std_msgs/msg/String
    qos: {history: KEEP_LAST, depth: 10, reliability: RELIABLE}
```

Use `NO_GENERATE` when an included document has an existing implementation but does not provide the generated class's base:

```yaml
codegen:
  cpp:
    role: NO_GENERATE
```

`BASE_CLASS` and `NO_GENERATE` describe included provider documents, and the generator reports an error if the root carries either.
`NODE` describes the root, and the generator reports an error if an included document it walks into carries it.
A root without `codegen.cpp` is also valid.

### Publisher type

`BASE_CLASS` accepts an optional `publisher_type`, the C++ publisher class template that the base class's `create_publisher` returns.
It defaults to `rclcpp::Publisher`, and `header` must declare it.
A base class whose `create_publisher` returns `rclcpp_lifecycle::LifecyclePublisher` sets it that way:

```yaml
codegen:
  cpp:
    role: BASE_CLASS
    class: rclcpp_lifecycle::LifecycleNode
    header: rclcpp_lifecycle/lifecycle_node.hpp
    publisher_type: rclcpp_lifecycle::LifecyclePublisher
```

The generated class declares each publisher as `<publisher_type><MessageT>::SharedPtr`.
`rclcpp_lifecycle::LifecycleNode::on_activate` and `on_deactivate` activate and deactivate its lifecycle publishers.
A subclass that overrides those callbacks calls the base class's implementation to keep that behavior.

### Lifecycle nodes

`BASE_CLASS` accepts an optional `lifecycle` boolean, false by default.
`nodl://nodl_common_interfaces/lifecycle_node` sets it to true:

```yaml
codegen:
  cpp:
    role: BASE_CLASS
    class: nodl_runtime_cpp::LifecycleNode
    header: nodl_runtime_cpp/lifecycle_node.hpp
    publisher_type: rclcpp_lifecycle::LifecyclePublisher
    lifecycle: true
```

A generated node with a `lifecycle: true` base creates its subscriptions and service servers when the node activates and destroys them when it deactivates.
Each `sub_<name>_` member is a `nodl_runtime_cpp::Managed<rclcpp::Subscription<MessageT>>`, and each `srv_<name>_` member is a `nodl_runtime_cpp::Managed<rclcpp::Service<ServiceT>>`.
The constructor initializes them with the same `on_<name>` callback binding as a node that is not a lifecycle node, and each subscription with the same QoS.
The members are private, so only the generated class touches them.
Within each kind, endpoints are created in the order they appear in the NoDL document.

Each service client and action client exists for the lifetime of the node, and the node hands it out only while it is active.
The `cli_<name>_` member is a protected `nodl_runtime_cpp::Gated<rclcpp::Client<ServiceT>>`, and the `action_cli_<name>_` member is a protected `nodl_runtime_cpp::Gated<rclcpp_action::Client<ActionT>>`.
The constructor creates the client with the same name as a node that is not a lifecycle node.
`get()` returns the client while the node is active and null otherwise, so the authored class checks the result before it calls:

```cpp
if (auto client = cli_trigger_.get()) {
  client->async_send_request(std::make_shared<std_srvs::srv::Trigger::Request>());
}
```

Because the client exists from construction, it is discoverable and matches its server while the node is inactive.
Service clients are created first, then action clients, then subscriptions, then service servers, ahead of the members of an authored subclass.

The base class named by `class` must be or derive from `nodl_runtime_cpp::LifecycleNode`, as the node in `nodl://nodl_common_interfaces/lifecycle_node` is.
Otherwise the generated code does not compile.
See the `nodl_runtime_cpp` overview for when these endpoints are created and destroyed relative to the lifecycle hooks.
To move a handwritten lifecycle node to a generated one, see [Migrating a handwritten lifecycle node](https://nodl.readthedocs.io/en/latest/migrating-lifecycle-nodes.html).

Publishers and action servers are created in the constructor as for any other node.
An action server does not follow the activation of the node yet, and serves goals in every state, as tracked in [nodl issue 261](https://github.com/ros-tooling/nodl/issues/261).

A `transient_local` subscription of a lifecycle node receives its latched messages after the node activates, and not while it is unconfigured or inactive.
While the node is unconfigured or inactive its subscriptions and service servers are absent from the graph, so conformance of such a node needs it configured and activated first.

Migration: `BREAKING CHANGE:` a node derived from `nodl://nodl_common_interfaces/lifecycle_node` no longer has its subscriptions or service servers while it is unconfigured or inactive.
Messages published in those states, including latched messages, are not delivered to the `on_<name>` callbacks until the node activates.
Service requests sent in those states are not served, and the services are not discoverable.

Migration: `BREAKING CHANGE:` the service clients and action clients of such a node are `Gated` members and no longer `SharedPtr` members.
Replace `cli_x_->call(...)` with `if (auto client = cli_x_.get()) { client->call(...); }`, and the same for `action_cli_x_`.
`get()` is null while the node is unconfigured or inactive, so calls are not sent in those states.

### Namespace

`NODE` accepts an optional `namespace`, which may be nested with `::`:

```yaml
nodl_version: 2
codegen:
  cpp:
    role: NODE
    namespace: my_pkg::nodes
include:
  - ref: nodl://nodl_common_interfaces/node
```

The generated header declares the class inside the namespace, and the source defines the constructor inside it,
so subclasses inherit from `my_pkg::nodes::MyNodeBase`.
The parameter structs live under it too, as `my_pkg::nodes::my_node_base::Params`.
ROS parameter names never include the namespace.
Without a `namespace`, the class is generated in the global namespace.

### Callback groups

Set `codegen.cpp.callback_groups` in the root node document to assign generated C++ subscriptions, service servers, service clients, action servers and action clients to named groups.
A group lists its endpoints under `subscriptions`, `service_servers`, `service_clients`, `action_servers` and `action_clients`.
This example puts the `work` subscription and `status` service in separate groups:

```{literalinclude} /../../test_nodl_generators/callback_groups/cpp/separate.nodl.yaml
:language: yaml
```

Use exact endpoint names as declared in the {repo}`test_nodl_generators/callback_groups/cpp/interface.nodl.yaml`, before namespaces and remapping.
Register that file alongside the root when using `ament_nodl_register()`.
Each named group needs at least one endpoint, and each endpoint can belong to one group.
Unassigned endpoints use the node's default group.
A handler that waits for a service response or an action result needs its client in a different group from the handler's own.
A client in the handler's mutually exclusive group never receives the response while the handler waits.

This example gives a subscription, a service client, an action server and an action client each their own group, using the {repo}`endpoints interface <test_nodl_generators/callback_groups/cpp/endpoints_interface.nodl.yaml>`:

```{literalinclude} /../../test_nodl_generators/callback_groups/cpp/endpoints_separate.nodl.yaml
:language: yaml
```

See the [ROS callback groups guide](https://github.com/ros2/ros2_documentation/blob/rolling/source/ROS-Framework/nodes/Working-with-nodes/Using-callback-groups.rst) for group types and executor behavior.
On the tested Lyrical and Rolling versions, repeated invocations of one subscription serialize even in a reentrant group.
Generated lifecycle nodes reuse the configured groups when recreating managed subscriptions and services on activation.
`handle_parameter_update` does not run in a configured group, because it runs on the thread that sets the parameter.
That is usually a parameter service call, which the node's default group serves.

### Deferred service responses

List service servers under `codegen.cpp.deferred_service_servers` in the root node document to answer their requests after the callback returns.
Names match the declarations exactly, as in `callback_groups`, and a name that is not a service server of the document is an error.

```yaml
codegen:
  cpp:
    role: NODE
    deferred_service_servers: [~/add_two_ints]
```

The generated callback of a listed service takes a `nodl_runtime_cpp::Responder` instead of a response:

```cpp
virtual void on_add_two_ints(
  example_interfaces::srv::AddTwoInts::Request::SharedPtr request,
  nodl_runtime_cpp::Responder<example_interfaces::srv::AddTwoInts> responder) = 0;
```

An unlisted service keeps the `(request, response)` signature.
A non-empty list adds `nodl_runtime_cpp` to the dependencies of the generated library.
The `nodl_runtime_cpp` overview describes the `Responder`, and the guide [Calling services without blocking](https://nodl.readthedocs.io/en/latest/calling-services-without-blocking.html) has an example.
In a lifecycle node, a request that is pending when the node deactivates gets no response, and its caller sees a timeout.
The node logs one warning for that request, naming the service, when its handler answers or gives up, and keeps running.
`handle_deactivate` runs while the service still exists, so a node that tracks its pending requests can answer them there.
A client stays usable for a call made while the node was active, so a backend reply that arrives after deactivation still reaches its callback.
After reactivation the service answers new requests as before.

### Walking the include tree

The generator walks the include tree from the root and decides, for each included document, by its `codegen.cpp`:

| Included document | Generated | Walk continues into its includes |
|---|---|---|
| No `codegen.cpp` | Yes | Yes |
| `role: BASE_CLASS` | No, its class becomes the base | No |
| `role: NO_GENERATE` | No | No |

An included document with `codegen.cpp` is a **provider**: an existing implementation handles it and everything it includes,
so the generator does not look inside.
The root and every document without `codegen.cpp` are merged into the one document the generator scaffolds.

```
root (being generated — no codegen)
 ├── include: nodl://nodl_common_interfaces/node   [BASE_CLASS → provider]
 │    → /rosout, /parameter_events, …               not generated
 └── own: /status                                   scaffolded
```

### Inheritance chains

A base-class provider can itself include another base class.
`rclcpp_lifecycle::LifecycleNode` extends `rclcpp::Node`:

```
root (being generated)
 └── include: nodl://nodl_common_interfaces/lifecycle_node   [codegen: BASE_CLASS → provider]
      └── include: nodl://nodl_common_interfaces/node        [codegen: BASE_CLASS, not visited]
           → /rosout, /parameter_events, …                    provided by lifecycle_node
```

The walk stops at `LifecycleNode`, so it never visits the inner `rclcpp::Node`.
The generator sees exactly one base class, the outermost provider, and inherits from it.

The walk also stops at a `NO_GENERATE` provider.
If it transitively includes a `BASE_CLASS`, that base is hidden from the generator.
The root must include another visible `BASE_CLASS` provider or C++ generation fails with the normal no-base-class error.

### Error: multiple direct base classes

If the root document directly includes two unrelated base-class providers, the generator rejects the input — C++
single-inheritance means it cannot produce a class that inherits from two unrelated node types:

```
root
 ├── include: nodl://nodl_common_interfaces/node             [codegen: BASE_CLASS]
 └── include: nodl://nodl_common_interfaces/lifecycle_node   [codegen: BASE_CLASS]
```

These are siblings, so the walk reaches both.

### No base class

A document that does not include any `codegen.cpp.role: BASE_CLASS` provider is also an error.
Every generated node must inherit from a concrete base.

## Parameters

The C++ parameter structs are generated with [`generate_parameter_library`](https://github.com/PickNikRobotics/generate_parameter_library), which is bundled with `nodl_generator_cpp`.
The NoDL parameter schema is a formalization of its implicit schema, so NoDL parameters convert to it directly.

The generator converts NoDL parameters to a YAML file in that format, then delegates to the library to produce the
C++ parameter header.
Dotted NoDL names remain flat in the source document, while the intermediate YAML is nested as that format requires.
For example, `colour.r` is available as `params()->colour.r` and retains `colour.r` as its ROS parameter name.
No `declare_parameter()` calls appear in the generated templates.

The generated base class keeps its parameter values current, and gives the subclass two protected members:

```cpp
protected:
  my_node::ParamListener param_listener_;
  std::shared_ptr<const my_node::Params> params() const;
```

`params()` returns an immutable snapshot of the values.
Each successful parameter update publishes a new snapshot, and a snapshot that was returned earlier never changes.
The values stay current in every state of a lifecycle node, including while it is unconfigured.

The snapshot is safe to read from any callback group and any executor thread.
Bind it once to read several fields from the same version, because two calls to `params()` can return different versions:

```cpp
const auto p = params();
const double ratio = p->numerator / p->denominator;
```

A set of several parameters, such as `set_parameters_atomically`, publishes one snapshot, so a reader never sees a mix of old and new values from that set.
The base class holds no lock while subclass code runs, and a callback registered with `param_listener_.setUserCallback` replaces the one the base class installs, so subclasses do not register one.

The snapshot follows `generate_parameter_library`, which updates in an on-set parameter callback.
It is updated for every parameter set on the node, including those the library does not own.
If a later on-set callback rejects the change, the snapshot already holds the new values while the node's parameters keep the old ones.
NoDL cannot undo that, so reject changes through the NoDL `validation` of a parameter where possible.

To react to an update, override the protected `handle_parameter_update`, which the base class declares for a node with parameters:

```cpp
void handle_parameter_update(const my_node::Params & params) override
{
  controller_.set_gain(params.gain);
}
```

The base class stores the new snapshot first, then calls the hook with it, holding no lock.
The reference is valid for the call, so copy it or call `params()` to keep the values.
The default does nothing, and the hook is not called for the initial values.
A node without parameters has no hook.

The hook has the following rules:

- It is called for a change to any parameter of the node, not only the ones NoDL generated, and it does not say which changed.
- It cannot reject a change, so reject a value through the NoDL `validation` of the parameter.
- It must not set parameters, because rclcpp throws when an on-set callback does.
- It runs on the thread that set the parameter, usually in the default callback group.
- An exception propagates out of the call that set the parameter, for example `set_parameter` throws it.
  The new snapshot is already in place by then.
- A lifecycle node calls it only while the node is inactive or active.
  The state is read when the update arrives, so it is never called during a transition.
  `params()` is current in every state, so read it in `on_configure` and `on_activate` for values set earlier.
  A parameter set from another thread during a transition updates `params()` without calling the hook, and the transition handler may already have read the old value.
  A handler that must not miss such a set should not rely on a single read of `params()`.
  Sets through the parameter services are serialized with transitions in the default callback group, so they are not affected.

Migration: `BREAKING CHANGE:` the protected `params_` member is replaced by `params()`, which returns `std::shared_ptr<const Params>`.
Replace `params_.x` with `params()->x`.
Code that copied `params_` once at construction now sees later updates through `params()`.

Parameters declared by providers and their includes (e.g. `use_sim_time` from `rclcpp::Node`) are not generated,
and do not appear in the intermediate YAML or the generated header.

## CLI reference

The CMake macro calls the generator internally, but it can also be used standalone for scripting or debugging.

### Code generation

```bash
python -m nodl_generator_cpp \
  --nodl-file my_node.nodl.yaml \
  --output-dir generated/ \
  --target-name my_node
```

| Flag | Required | Description |
|---|---|---|
| `--nodl-file` | Yes | Path to the NoDL document. |
| `--output-dir` | Yes | Directory to write generated files into (created if absent). |
| `--target-name` | Yes | Used verbatim as the C++ class name (PascalCased) and the stem of all generated filenames. A single trailing `_base` is stripped to form the runtime node name. Must be a valid C++ identifier. |
| `--include-prefix` | No | Place the generated headers under `PREFIX/` in the output directory, and include them by that path. One or more `/`-separated path segments, such as `my_package` or `my_package/detail`. Each segment starts with a letter, digit, or underscore and continues with letters, digits, `_`, `.`, or `-`. Backslashes and the segments `.` and `..` are rejected. The `.cpp` and the parameter YAML stay at the output directory root. Without the flag, headers are written to the output directory itself. |

### Dependency discovery

```bash
python -m nodl_generator_cpp \
  --nodl-file my_node.nodl.yaml \
  --output-dir generated/ \
  --target-name my_node \
  --cmake-deps
```

The `--cmake-deps` flag loads and walks the document the same way as the full generator but stops before
template rendering.
It writes a `<target>_deps.cmake` file containing three CMake variables:

| Variable | Contents |
|---|---|
| `<target>_NODL_SOURCES` | Absolute paths to the root NoDL file and every transitive include. |
| `<target>_ROS_DEPS` | Sorted, deduplicated ROS package names needed by the generated code. |
| `<target>_GENERATED_FILES` | The paths the full generator will produce, relative to the output directory and including `--include-prefix` for headers. |

This is what the `nodl_generate_cpp()` CMake macro calls at configure time to set up `find_package`, file watching,
and the `add_custom_command` output list.

## Relationship to other packages

The NoDL document consumed by this generator is validated by `nodl_schema`.
Include resolution and the document tree are provided by `nodl_schema`'s loader.
The `codegen.cpp` sub-object is opaque to `nodl_schema` — its schema and interpretation are owned entirely by this
package.
`nodl_common_interfaces` registers the shared base-type descriptions (`nodl://nodl_common_interfaces/node`
and `nodl://nodl_common_interfaces/lifecycle_node`) that the generator's include references resolve against.
For registering a NoDL document with the ament index, see the `ament_nodl` package.

## Endpoint aliases

Set `alias` on a publisher, subscription, service server/client, or action server/client to shorten its generated member and callback names.
The ROS graph name remains `name`.
Without an alias, generation keeps its existing naming.

```yaml
nodl_version: 2
subscriptions:
  - name: /whatever/my/topic/is
    alias: good_name
    type: std_msgs/msg/String
    qos:
      history: KEEP_LAST
      depth: 10
      reliability: RELIABLE
```

This generates `sub_good_name_` and `on_good_name` in C++, or `self.sub_good_name` and `on_good_name` in Python.
The subscription still listens on `/whatever/my/topic/is`.
Aliases start with a lowercase ASCII letter and contain only ASCII letters, digits, and underscores.
Existing prefixes (`pub_`, `sub_`, `srv_`, `cli_`, `action_srv_`, `action_cli_`) and C++ trailing underscores remain.
Callbacks use the alias too, including action goal, cancel, accepted (C++), and execute (Python) callbacks.
Prefixes make language keywords such as `class` safe aliases.
Generators reject duplicate generated members, including collisions with endpoints that have no alias.
Python also rejects duplicate callback names; C++ callbacks can overload.
C++ also rejects aliases with double underscores or a trailing underscore, which would produce reserved identifiers.
