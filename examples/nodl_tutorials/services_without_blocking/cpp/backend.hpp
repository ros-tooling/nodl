// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
#pragma once

#include "example_interfaces/srv/add_two_ints.hpp"
#include "nodl_tutorial_services_without_blocking/backend_base.hpp"

class Backend : public BackendBase
{
protected:
  void on_backend_add_two_ints(
    example_interfaces::srv::AddTwoInts::Request::SharedPtr request,
    example_interfaces::srv::AddTwoInts::Response::SharedPtr response) override
  {
    response->sum = request->a + request->b;
  }
};
