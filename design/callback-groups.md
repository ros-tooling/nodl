# #232: Declarative C++ callback groups

Status: Implemented for review on the stated base, including both design-review corrections.
Base: upstream `main` at `11cb6caf16cc0103053bbdc8c0698351c08e7bf5`, verified 11 November 2026.
Issue: [#232](https://github.com/ros-tooling/nodl/issues/232), part of [#214](https://github.com/ros-tooling/nodl/issues/214).

# I. Design Contract

## Proposal and scope

Let authors assign generated C++ subscriptions and service servers to named callback groups through `codegen.cpp`.
This permits independent handlers to make progress under a multithreaded executor without handwritten endpoint construction.
Emerson [prefers proposal A](https://github.com/ros-tooling/nodl/issues/232#issuecomment-6453375231) to reduce boilerplate; the detailed contract below remains a recommendation.

Initially support regular nodes and the proposed activation-gated lifecycle bases.
Defer handwritten configuration B, Python, clients, actions, public group access, executor configuration, and lifecycle-transition scheduling.
Core interface validation and conformance must not interpret callback groups.

Required outcomes:

- Absent metadata must preserve existing generated behavior.
- Assigned endpoints must use the declared group; unassigned endpoints must use the ROS default group.
- Invalid or duplicate assignments must fail generation before outputs are written.
- Lifecycle gates must retain their existing behavior independently of group assignment.
- A runtime fixture must prove separate-group concurrency, shared-group serialization, and overlap between distinct endpoints in one reentrant group.

## Critical boundary and readiness

Callback groups control scheduling; activation gates control admission to application handlers.
Neither provides a guarantee that a lifecycle transition waits for an already-running handler.
Separate groups may permit overlap with lifecycle hooks; authors must synchronize shared application state.

Checked-in generator and runtime fixtures now cover the behavior described below.
Activation-gated integration was also verified in a temporary composition with the open lifecycle dependency; this does not mean that dependency is merged.

The user accepted proposal A, the initial endpoint scope, root-owned exact-name assignments, and the lifecycle-overlap contract.
No #232 implementation branch existed before this design worktree was created.

# II. Engineering Design

## Proposed code tree

Existing owners, with new fixture paths to be selected during implementation:

```text
nodl_generator_cpp/nodl_generator_cpp/
  schemas/codegen_cpp.schema.yaml  Group syntax on role NODE only.
  models.py                       Regenerated typed metadata.
  generate.py                     Retain root configuration; validate owned endpoints.
  template.py                     Explicit group/member context for rendering.
  templates/node.{hpp,cpp}.j2      Retained groups and endpoint options.
nodl_generator_cpp/test/           Schema, ownership, errors, golden output.
test_nodl_generators/              Canonical C++ concurrency and lifecycle fixtures.
nodl_generator_cpp/doc/overview.md Author configuration and concurrency limits.
```

Reuse runtime gate helpers; change their interfaces only if forwarding is insufficient.
No new dependency or core schema field is expected.

## Metadata and validation

Proposed example; endpoint declarations and provider includes are omitted:

```yaml
codegen:
  cpp:
    role: NODE
    callback_groups:
      processing:
        type: MUTUALLY_EXCLUSIVE
        subscriptions: [image]
      control:
        type: MUTUALLY_EXCLUSIVE
        service_servers: [status]
```

The generator schema must accept `MUTUALLY_EXCLUSIVE` and `REENTRANT`.
Group identifiers must match `^[a-z][a-z0-9_]*$`; generated members use a fixed prefix, for example `nodl_callback_group_processing_`.
Each group must contain at least one endpoint assignment.
Unknown fields, unsupported endpoint categories, invalid types, repeated assignments within or across groups, and unknown endpoints must fail.
The error must identify the group, category, and offending name.
The same endpoint name in different categories identifies different entities.

## Includes, names, and ownership

Only the root `NODE` metadata owns the group configuration.
Assignments may reference endpoints from ordinary includes that the generator owns.
Assignments must not target endpoints supplied by `BASE_CLASS` or excluded by `NO_GENERATE`.
Included `NODE` metadata remains invalid; no group inheritance or override policy is introduced.

Match exact declared names within their endpoint category, before namespaces or remappings.
`image`, `/image`, and `~/image` remain distinct; globs and generated C++ member names are not selectors.
Group identifiers are local C++ configuration names, not ROS graph names.

The [current planner](https://github.com/ros-tooling/nodl/blob/11cb6caf16cc0103053bbdc8c0698351c08e7bf5/nodl_generator_cpp/nodl_generator_cpp/generate.py) already separates provider-owned and generated endpoints.
The [common merge](https://github.com/ros-tooling/nodl/blob/11cb6caf16cc0103053bbdc8c0698351c08e7bf5/nodl_schema/nodl_schema/composition.py) does not preserve codegen metadata.
Retain root groups in the planner and validate against the final generated endpoint set; do not change generic composition to recover metadata.
Both `cmake_deps()` and `generate_cpp()` must call the same semantic assignment validator after planning and before producing output.
Tests must prove invalid assignments fail both CLI modes without writing output files.

## Construction and lifecycle integration

```text
root metadata + owned endpoints -> validated assignments
    -> construct ROS node -> create and retain groups -> create endpoints
    -> executor schedules callback -> existing lifecycle gate -> handler
```

Create groups once, before endpoints, and retain them until the endpoints are destroyed.
Use `SubscriptionOptions.callback_group` for subscriptions and the callback-group creation argument for service servers.
When metadata is absent, preserve existing creation calls rather than changing their defaults.
Do not create executor threads or change QoS from this metadata.

Upstream lifecycle evidence as of this design:

| PRs | Verified state | Integration constraint |
| --- | --- | --- |
| [#269](https://github.com/ros-tooling/nodl/pull/269), [#270](https://github.com/ros-tooling/nodl/pull/270) | Open | C++ lifecycle base and gated subscriptions/services; not merged into the stated base. |
| [#271](https://github.com/ros-tooling/nodl/pull/271), [#275](https://github.com/ros-tooling/nodl/pull/275) | Open | Preserve client/action behavior; these categories are outside the first scope. |
| [#281](https://github.com/ros-tooling/nodl/pull/281), [#283](https://github.com/ros-tooling/nodl/pull/283) | Draft | Shared generator paths, parameter locking and refresh; no group assignment for parameter hooks. |

Retain the existing subscription gate wrapper and add endpoint options around it.
The [gated-service helper](https://github.com/ros-tooling/nodl/blob/4041fde765112fcdf6fddb8fa557a52862e7cd95/nodl_runtime_cpp/include/nodl_runtime_cpp/active_only_service.hpp) already forwards QoS and callback-group arguments.
Do not duplicate its admission logic.

The [proposed lifecycle base](https://github.com/ros-tooling/nodl/blob/4041fde765112fcdf6fddb8fa557a52862e7cd95/nodl_runtime_cpp/include/nodl_runtime_cpp/lifecycle_node.hpp) opens the gate before `handle_activate` and closes it after a successful `handle_deactivate`.
Admission is checked when the wrapper executes, not a promise about middleware arrival time.
Closing the gate does not interrupt a handler already admitted.
Keep groups across transitions; do not recreate endpoints or groups on activation.
Lifecycle and parameter infrastructure keep their existing group assignment.
An application status service remains gated even if assigned to another group.
Parameter locking does not make other application state thread-safe.

## Test and delivery contract

| Requirement | Evidence to deliver |
| --- | --- |
| Syntax and failure rules | Schema/model tests for both types, malformed IDs, empty groups, unknown fields/categories, and duplicate assignments. |
| Ownership and exact names | Include-tree tests for owned/provider endpoints, root-only metadata, category distinctions, and relative/absolute/private names. |
| Construction and defaults | Golden output plus compilation; group initialization before endpoints, retained references, both QoS/group arguments forwarded, unchanged no-metadata output. |
| Scheduling | Coordinated runtime barriers: separate groups permit a status response during blocked work; a shared group serializes; distinct endpoints in the same reentrant group overlap. |
| Lifecycle | Assigned handlers are gated when inactive, deliver when active, and retain assignments after repeated transitions; explicitly exercise possible hook/handler overlap. |
| Compatibility | Supported-distribution builds and existing generator tests; tested documentation uses the checked-in fixture. |

Register concurrency executables explicitly with ament/CTest under `BUILD_TESTING`; `add_cpp_fixture()` alone only builds them.
Use bounded waits, release blocked callbacks on failure, isolate ROS communication between parallel tests, and prove registration with `colcon test` results.

Phase 1: schema, planner, generation, ordinary-node fixture, and author documentation.
Gate: validation/golden tests and compiled runtime concurrency checks pass.
Phase 2: compose with the settled #269/#270 interfaces and add lifecycle fixture coverage.
Gate: lifecycle admission and transition/concurrency tests pass without changing gating policy.
Check compatibility with the latest parameter-stack templates before final review; do not require those drafts to merge solely for this feature.

Keep edits to shared generator templates serialized with lifecycle work.
Record the exact dependency SHAs when implementation starts; do not silently stack on every lifecycle draft.
Stop for review if integration requires changed gate semantics, provider ownership, a public C++ customization API, or broader endpoint scope.

Alternative B remains viable and more flexible for sharing groups with handwritten endpoints, but adds constructor API and configuration boilerplate.
Supporting both now would add precedence and testing combinations without a demonstrated requirement.

Existing documents need no migration.
Removing group metadata restores default scheduling; it may reduce concurrency, so application behavior must be rechecked.

## Final audit

The implementation adds root-only metadata, generated models, one assignment validator shared by both entry points, template wiring, and author documentation.
The new golden case and `test_callback_groups.py` cover generation and failure behavior.
The canonical fixtures live in `test_nodl_generators/callback_groups/cpp`; `ament_add_gtest(test_cpp_callback_groups ...)` registers their execution with CTest.
Fixture libraries use `STATIC NO_INDEX` and do not change installed resources or exported APIs.

Verification:

- Jazzy: `colcon test` for `nodl_schema`, `nodl_generator_common`, `nodl_generator_cpp`, `nodl_generator_py`, and `test_nodl_generators` reported 843 checks, no errors or failures, and four skips.
  The skips are two optional pyright tests, one environment-dependent setuptools develop test, and the gate-specific case unavailable with main's ungated lifecycle provider.
- Humble: compiled the actual generated outputs and ran the same registered C++ runtime fixture successfully; its gate-specific case is likewise unavailable.
- Gated lifecycle: a temporary source composition with #270 at `57510a9cd1cf3b84003dd5771b2360311ed80a6c` passed all six runtime cases with no skips.
  Composition required resolving overlapping generator edits and forwarding group options through the existing wrappers; none of that upstream implementation was copied into this main-based diff.
- Repository pre-commit checks and the combined Sphinx build with warnings as errors passed.

No accepted metadata or ownership semantics were changed.
Lyrical/Rolling remain CI verification, and final gated integration requires reconciliation with whichever lifecycle revisions merge.
The draft PR must state those limits and must not claim the lifecycle stack has merged or close #232 on partial integration evidence.

## Integration update: merged wrapper and managed subscriptions

The feature branch is rebased onto main at `03c3b491e829d2491a61bf8edaa1fe83bf915e23`, which includes the merged #290 lifecycle wrapper.
The earlier #270 gate composition above is historical evidence, not verification of the current managed-subscription design.
PR #292 remains a separate draft dependency at `faaba7ddefec69293b3c0cac68d84175c0186a1e`.
No #292 runtime, schema flag, or managed endpoint implementation is imported into this main-based feature.

Lyrical and Rolling exposed a service creation API difference in the initial feature commit.
Assigned service servers now use `rclcpp::ServicesQoS()` with rclcpp 28 and newer and the equivalent default RMW profile on older versions.
Both calls preserve default service QoS and pass the configured group explicitly.
Unassigned service creation remains unchanged.

`LifecycleSubscriptionRetainsItsConfiguredGroup` inspects ROS endpoint registration, checks that the work subscription uses a nondefault mutually exclusive group, and checks the same group identity after deactivate/reactivate.
The isolated #292 composition additionally asserts that no work subscription is registered while inactive, so the second assertion observes a recreated endpoint.

Two integration edits are required when combining the templates with #292:

- Forward `SubscriptionOptions.callback_group` inside the managed subscription creation lambda on every activation.
  Capturing `this` accesses the retained group handle; do not capture constructor-local options by reference.
- Include `callback_groups` in #292's `has_body` condition, so a lifecycle node containing only subscriptions still creates its groups in its constructor body.

These edits belong to the eventual combined templates and are tested in the isolated composition.
They cannot be applied to main's current constructor-only generation path without importing the draft implementation.
Retain group members before managed endpoint members, so group handles outlive endpoint destruction and unregistration.
The managed-subscription proposal leaves service servers unchanged; the historical gate-specific test is not a claim that services are gated by #292.

Updated verification results:

- Main-based Jazzy full suite: 843 reported checks with no failures and four existing skips, followed by a rebuilt runtime target that includes the new registration regression (seven cases, six passed and the historical gate case skipped).
- Humble: regenerated outputs compiled and the same seven runtime cases completed with six passed and the historical gate case skipped.
- Isolated #292 composition: eight runtime cases completed with seven passed and the historical gate case skipped, including group registration through reactivation and a subscription-only lifecycle node.
- Negative control: replacing the managed factory's configured group with `nullptr` failed the new nondefault-group assertion; restoring the assignment passed.
- Required formatting/lint checks passed after the regression addition.

## Accepted reentrant test contract update

The user accepted testing overlap between distinct endpoints in one reentrant group instead of requiring repeated invocations of a subscription to overlap on every supported ROS version.
The runtime fixture checks the actual group type, verifies that its work subscription and status service are registered in the same nondefault reentrant group, and requires the status response while the work handler is blocked.
The existing shared mutually exclusive fixture checks the opposite scheduling result.
No timeouts are increased and no new tests or distributions are skipped.

This separates NoDL's group assignment contract from ROS's per-endpoint dispatch implementation.
ROS PR [ros2/rclcpp#2985](https://github.com/ros2/rclcpp/pull/2985) intentionally locks callback dispatch so disabling callbacks can wait for application work to finish safely.
Whether the resulting same-subscription serialization should change the documented reentrant semantics is a separate upstream/WG question.
The Lyrical/Rolling limitation is documented in the author guide; NoDL does not patch or bypass the upstream mutex.

Verification after the accepted update: the seven-case runtime target passed on Jazzy and unmodified Lyrical, with only the existing historical gate case skipped.
The new distinct-endpoint reentrant test also passed 100 repeated runs on Lyrical with Cyclone DDS.
The isolated #292 composition passed its eight runtime cases with the same historical gate skip, including the managed registration and subscription-only lifecycle checks.

## Rebase onto merged lifecycle support

Main at `c5fcb9e` includes managed subscriptions (#292) and managed service servers (#305).
The earlier isolated composition and gate results are historical.
The generator creates each configured group once and forwards it every time a managed endpoint is created.
The runtime test checks that both endpoints disappear on deactivation and reappear in their original groups on reactivation.

## Python generator

Task 2 of the plan adds the same configuration to `codegen.python`, and differs from C++ as follows:

- The root carries it under a new root-only `role: NODE`, because `codegen.python` rejected every role on the root before.
  `NODE` accepts only `callback_groups`, and the provider roles reject it.
- The generator creates each group right after `super().__init__()`, sorted by name, as `self._nodl_callback_group_<name>`, and passes it as `callback_group=` to `create_subscription` and `create_service`.
- There is no version guard, because rclpy has accepted a callback group on both calls since before Humble.
- The GIL limits the benefit of separate groups to handlers that block or release it.
- A `Managed` create lambda reads the member each time it runs, so every activation reuses the configured group object.
  rclpy holds group members as weak references, so a destroyed subscription or service leaves its group once it is collected.
- Validation is the shared `validate_callback_groups` of `nodl_generator_common`, run before any output is written in both CLI modes.

## C++ clients and action endpoints

Task 3 of the plan extends `codegen.cpp.callback_groups` with `service_clients`, `action_servers` and `action_clients`, with the same constraints and the same shared validation as the existing lists.
Only endpoints the root document generates can be assigned.

- **Construction order.**
  Lifecycle libraries construct their `Gated` clients in the constructor's member initializer list, before the constructor body runs.
  The groups are therefore members declared before every endpoint, and the initializer list creates them straight after the base class.
  They are destroyed after all endpoints.
  The generated output is unchanged for a document without `callback_groups`.
- **Service clients.**
  A client with a group is created as `create_client<T>(name, qos, group)`.
  The QoS argument is `rclcpp::ServicesQoS()` on rclcpp 28 and later and `rmw_qos_profile_services_default` before that, behind the same `RCLCPP_VERSION_GTE(28, 0, 0)` guard as service servers.
  Clients without a group keep the one-argument call.
- **Action servers.**
  A server with a group passes `rcl_action_server_get_default_options()` and then the group to `rclcpp_action::create_server`.
  Lifecycle libraries create action servers in the constructor today.
  Action server management is tracked in #261, and a managed action server must keep the configured group and remove itself from it on deactivation, as managed subscriptions do.
- **Action clients.**
  A client with a group is created as `rclcpp_action::create_client<T>(node, name, group)`.
- **Runtime tests.**
  A `work` handler that waits for a service response or an action result completes when the client has its own group, and times out when the client shares the handler's mutually exclusive group.
  An action server in its own group finishes a goal while the handler blocks, and waits for the handler when they share a group.
  A lifecycle library keeps its client groups across deactivation and reactivation.

## Python clients and action endpoints

Task 4 of the plan extends `codegen.python.callback_groups` with `service_clients`, `action_servers` and `action_clients`, matching the C++ schema and the same shared validation.

- The generator passes the group as `callback_group=` to `create_client`, `rclpy.action.ActionServer` and `rclpy.action.ActionClient`, and only for assigned endpoints.
  Output for a document that assigns only subscriptions and service servers is unchanged.
- Lifecycle bases construct their `Gated` clients in `__init__`, after the groups, so no reordering is needed.
  A gated client keeps its group across deactivation and reactivation because the client lives as long as the node.
- Lifecycle bases create action servers in `__init__` today.
  Managed action servers are tracked in #261, and they must keep the configured group as managed subscriptions do.
- The runtime tests mirror the C++ ones.
  A `work` handler that waits for a service response or an action result completes when the client has its own group, and times out when the client shares the handler's mutually exclusive group.
  An action server in its own group accepts a goal while the handler blocks, and waits for the handler when they share a group.
  A lifecycle node keeps its client groups across deactivation and reactivation.
