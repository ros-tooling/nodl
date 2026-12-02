# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.22)
project(nodl_tutorial_services_without_blocking)

find_package(ament_cmake REQUIRED)
find_package(ament_nodl REQUIRED)
find_package(nodl_generator_py REQUIRED)

nodl_generate_py(backend_py_base nodl/backend.nodl.yaml NO_INDEX)
nodl_generate_py(frontend_py_base nodl/frontend.nodl.yaml NO_INDEX)

install(PROGRAMS python/backend.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME backend_py)
install(PROGRAMS python/frontend.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME frontend_py)

if(BUILD_TESTING)
  # The frontend is a lifecycle node, so the test configures and activates it first.
  nodl_add_conformance_test(backend_py_conformance
    EXECUTABLE backend_py
    NODL_FILE nodl/backend.nodl.yaml)
  nodl_add_conformance_test(frontend_py_conformance
    EXECUTABLE frontend_py
    NODL_FILE nodl/frontend.nodl.yaml)
  # Fast DDS on Humble and Jazzy does not expose history/depth over discovery.
  set_property(TEST backend_py_conformance frontend_py_conformance APPEND PROPERTY
    ENVIRONMENT "RMW_IMPLEMENTATION=rmw_cyclonedds_cpp")

  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(services_without_blocking_tests test/test_services.py TIMEOUT 120)
endif()

ament_package()
