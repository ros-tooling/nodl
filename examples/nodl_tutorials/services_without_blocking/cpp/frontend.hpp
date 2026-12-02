// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <chrono>
#include <memory>
#include <string>

#include "example_interfaces/srv/add_two_ints.hpp"
#include "nodl_runtime_cpp/managed.hpp"
#include "nodl_runtime_cpp/responder.hpp"
#include "nodl_tutorial_services_without_blocking/frontend_base.hpp"
#include "rclcpp/rclcpp.hpp"

using std::chrono_literals::operator""ms;

class Frontend : public FrontendBase
{
protected:
  using AddTwoInts = example_interfaces::srv::AddTwoInts;

  // The callback returns at once and the reply of the backend answers the request, so the executor is free in between.
  void on_add_two_ints(
    AddTwoInts::Request::SharedPtr request, nodl_runtime_cpp::Responder<AddTwoInts> responder) override
  {
    if (auto client = cli_backend_add_two_ints_.get()) {
      client->async_send_request(request, [responder](rclcpp::Client<AddTwoInts>::SharedFuture future) {
        responder.send_response(*future.get());
      });
    }
  }

private:
  // A timer chains a call the same way, and handles the reply in the callback of the call.
  void on_timer()
  {
    if (auto client = cli_backend_add_two_ints_.get()) {
      auto request = std::make_shared<AddTwoInts::Request>();
      request->a = 1;
      request->b = 2;
      client->async_send_request(request, [this](rclcpp::Client<AddTwoInts>::SharedFuture future) {
        RCLCPP_INFO(get_logger(), "timer: 1 + 2 = %s", std::to_string(future.get()->sum).c_str());
      });
    }
  }

  nodl_runtime_cpp::Managed<rclcpp::TimerBase> timer_{
    *this, [this] { return create_wall_timer(100ms, [this] { on_timer(); }); }};
};
