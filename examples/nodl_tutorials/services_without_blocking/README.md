# nodl_tutorial_services_without_blocking

Generated nodes that call a service from inside a service handler and a timer without blocking an executor thread, in C++ and in Python.
The guide [Calling services without blocking](../../../nodl/doc/calling-services-without-blocking.md) walks through them.

| Executable | Node | What it does |
|---|---|---|
| `backend_cpp` | `backend` | Serves `/backend/add_two_ints`. |
| `frontend_cpp` | `frontend` | A lifecycle node that serves `~/add_two_ints` by answering later with the reply of the backend, and calls the backend from a timer. |
| `backend_py` | `backend_py` | Serves `/backend/add_two_ints`. |
| `frontend_py` | `frontend_py` | A lifecycle node that serves `~/add_two_ints` by awaiting the backend, and calls the backend from a timer. |

Build and test with `colcon build --packages-up-to nodl_tutorial_services_without_blocking`, then `colcon test --packages-select nodl_tutorial_services_without_blocking`.
Run one backend and the frontend of the same language, for example `ros2 run nodl_tutorial_services_without_blocking backend_cpp` and `frontend_cpp`, or the `_py` pair.
Then call `ros2 service call /frontend/add_two_ints example_interfaces/srv/AddTwoInts '{a: 2, b: 3}'` for C++, or `/frontend_py/add_two_ints` for Python.
