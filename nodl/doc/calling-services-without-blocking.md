# Calling services without blocking

A callback must not block waiting for something that another callback of the same executor produces, such as the reply to a service call.
This page covers the most common case, a callback that needs the answer of another service, such as a service handler that asks a backend.
It shows how a generated node does it, and what a lifecycle node does with a request that is still waiting when the node deactivates.
The example is a backend node that adds two integers, and a lifecycle frontend node that serves the same service by asking the backend.
A timer of the frontend also calls the backend and logs the result.
Both are built and run in CI.

## Why a callback must not wait

An executor runs a callback to completion on one of its threads.
Many results arrive as other callbacks of the same executor: the reply to a service call, the response and result of an action goal, a message on a subscription, or a future that a timer completes.
A callback that blocks until such a result arrives deadlocks on a single-threaded executor, because the only thread is the one that is blocked.
On a multi-threaded executor it works only while another thread is free and the callback group of the delivering callback lets it run, so it depends on the thread count and the group layout, and fails under load.
A callback that does not block instead returns control to the executor, which runs other callbacks, including the one that delivers the result, and finishes the work later.
Waiting on something outside the executor, such as a file or a worker thread, does not deadlock this way, but it still keeps the thread from running other callbacks.

## Lifecycle nodes

A lifecycle node destroys its service servers when it deactivates, and a handler that is still waiting then has no service to answer through.
These rules hold for a generated lifecycle node:

- A request that is pending when the node deactivates gets no response, and its caller sees a timeout.
- The node logs one warning for that request, naming the service, when its handler answers or gives up, and keeps running.
- `handle_deactivate` runs while the service still exists, so a node that tracks its pending requests can answer them there.
- A client stays usable for a call made while the node was active, so a backend reply that arrives after deactivation still reaches its callback.
- After reactivation the service answers new requests as before.

## Callers use a timeout

A request that the node drops on deactivation is never answered, and neither is one to a backend that is down.
A caller therefore never waits for a reply without a timeout, and treats a timeout as a failed call.

## Interface

The backend serves `/backend/add_two_ints`:

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/nodl/backend.nodl.yaml
:language: yaml
```

The frontend serves `~/add_two_ints` and has a client of the backend service:

::::{tabs}
:::{group-tab} Python

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/nodl/frontend.nodl.yaml
:language: yaml
```

The Python executables are `backend_py` and `frontend_py`, so the frontend serves `/frontend_py/add_two_ints`.
The `codegen.python.callback_groups` block puts the service and the client in one reentrant group, which the handler needs, as explained below.
:::
::::

## Implementation

::::{tabs}
:::{group-tab} Python
Define the service handler as `async def` and `await` the future that `call_async` returns.
The executor runs other callbacks while the handler is suspended, and sends the response when the handler returns:

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/python/frontend.py
:language: python
:start-at: async def on_add_two_ints
:end-before: def handle_activate
```

A callback that is not a coroutine, such as a timer callback, chains the rest of its work onto the future with `add_done_callback`:

```{literalinclude} ../../examples/nodl_tutorials/services_without_blocking/python/frontend.py
:language: python
:start-at: def on_timer(self)
:end-at: The backend added
```

The handler holds its callback group from the moment it starts until it returns, including while it waits.
A client in the same mutually exclusive group, which includes the default group, never receives its reply, and the handler waits forever.
Put the service and every client its handler awaits in one reentrant group, as in the interface above, or in groups that do not contain each other's entities.
A synchronous handler has no such constraint, because it never waits.

An `async def` handler of a lifecycle node can answer after the node deactivates.
The runtime drops that response and logs the warning described above, so the node keeps spinning.
:::
::::

## Example

The package registers the nodes and a test that runs the frontend on a single-threaded executor:
it checks that the handler and the timer get the backend's answer, and that a request pending at deactivation gets no response while the node keeps running and answers again after reactivation.
The package README lists the commands.
