# One contract for every node interface

NoDL is a specification to describe the interface of a ROS 2 node: its parameters, topics, services and actions, with their types and QoS.
The NoDL project provides the schema for this description, and tools that use it:

- **Code generation:** generate the rclcpp or rclpy code that declares a node's parameters and endpoints, so the node's own code holds only its behavior.
- **Documentation:** render an exact interface reference for each node, in Sphinx and rosdoc2.
- **Conformance:** check a running node against its description, from the command line or as a `colcon test`.
- **Inspection:** describe the interface of a running node, to start a description from existing code.
- **Validation:** check a description against the schema, and compare two descriptions.

:::{note}
**Status: v2 is out!**
The schema and APIs are reasonably stable, and we believe NoDL is ready for early adoption.
:::

```{toctree}
:maxdepth: 1

Home <self>
why-nodl
concepts
```

```{toctree}
:maxdepth: 1
:caption: Tutorials

tutorials/basics
tutorials/dummy-robot
```

```{toctree}
:maxdepth: 1
:caption: Guides

documenting
migrating-lifecycle-nodes
calling-services-without-blocking
using-message-filters
```

```{toctree}
:maxdepth: 1
:caption: Reference

schema
CMake API <_generated/cmake/index>
packages
```

```{toctree}
:maxdepth: 1

roadmap
```

## Source

Repository: <https://github.com/ros-tooling/nodl>
