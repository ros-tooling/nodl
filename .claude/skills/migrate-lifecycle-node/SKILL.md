---
name: migrate-lifecycle-node
description: Migrate a handwritten rclcpp_lifecycle or rclpy lifecycle node to a NoDL generated lifecycle node. Use when a node derives rclcpp_lifecycle::LifecycleNode or rclpy.lifecycle.LifecycleNode and should derive a generated base class that includes nodl://nodl_common_interfaces/lifecycle_node.
---

# Migrate a handwritten lifecycle node

Read `nodl/doc/migrating-lifecycle-nodes.md`, and do its checklist in order for the node.
Its example is in `examples/nodl_tutorials/lifecycle_migration`.
The runtime and generator overviews that it links to document what the generated base class does.

Verify with `colcon test --packages-select <package>`, then `colcon test-result --verbose`.
