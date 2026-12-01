# SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.22)
project(nodl_tutorial_services_without_blocking)

find_package(ament_cmake REQUIRED)
find_package(ament_nodl REQUIRED)
find_package(nodl_generator_cpp REQUIRED)
find_package(nodl_generator_py REQUIRED)

# The C++ nodes register their documents as backend and frontend.
nodl_generate_cpp(backend_base RESOURCE_NAME backend nodl/backend.nodl.yaml)
nodl_generate_cpp(frontend_base RESOURCE_NAME frontend nodl/frontend.nodl.yaml)

add_executable(backend_cpp cpp/backend.cpp)
target_include_directories(backend_cpp PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(backend_cpp PRIVATE backend_base)

add_executable(frontend_cpp cpp/frontend.cpp)
target_include_directories(frontend_cpp PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(frontend_cpp PRIVATE frontend_base)

install(TARGETS backend_cpp frontend_cpp
  DESTINATION lib/${PROJECT_NAME})

# The documents are already registered by the C++ targets.
nodl_generate_py(backend_py_base nodl/backend.nodl.yaml NO_INDEX)
nodl_generate_py(frontend_py_base nodl/frontend.nodl.yaml NO_INDEX)

install(PROGRAMS python/backend.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME backend_py)
install(PROGRAMS python/frontend.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME frontend_py)

if(BUILD_TESTING)
  nodl_add_conformance_test(backend_cpp_conformance
    EXECUTABLE backend_cpp
    NODE_NAME backend
    NODL_FILE nodl/backend.nodl.yaml)
  # A lifecycle node is configured and activated before the comparison.
  nodl_add_conformance_test(frontend_cpp_conformance
    EXECUTABLE frontend_cpp
    NODE_NAME frontend
    NODL_FILE nodl/frontend.nodl.yaml)
  nodl_add_conformance_test(backend_py_conformance
    EXECUTABLE backend_py
    NODL_FILE nodl/backend.nodl.yaml)
  nodl_add_conformance_test(frontend_py_conformance
    EXECUTABLE frontend_py
    NODL_FILE nodl/frontend.nodl.yaml)
  # Fast DDS on Humble and Jazzy does not expose history/depth over discovery.
  set_property(TEST backend_cpp_conformance frontend_cpp_conformance
    backend_py_conformance frontend_py_conformance APPEND PROPERTY
    ENVIRONMENT "RMW_IMPLEMENTATION=rmw_cyclonedds_cpp")

  find_package(ament_cmake_gtest REQUIRED)
  ament_add_gtest(test_frontend_cpp test/test_frontend.cpp TIMEOUT 120)
  target_include_directories(test_frontend_cpp PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
  target_link_libraries(test_frontend_cpp backend_base frontend_base)

  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(services_without_blocking_tests test/test_services.py TIMEOUT 120)
endif()

ament_package()
