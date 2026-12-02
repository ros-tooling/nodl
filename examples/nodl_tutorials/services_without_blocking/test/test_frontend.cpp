// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
// Runs the frontend and the backend on one single-threaded executor, so a handler that waits for the reply would hang the test.
#include <gtest/gtest.h>

#include <atomic>
#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <memory>
#include <string>

#include "cpp/backend.hpp"
#include "cpp/frontend.hpp"
#include "example_interfaces/srv/add_two_ints.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rcutils/logging.h"

using std::chrono_literals::operator""s;
using AddTwoInts = example_interfaces::srv::AddTwoInts;

namespace
{

std::atomic<bool> timer_reply_logged{false};

// The reply to the call of the timer is only logged, so the test reads the log.
void note_timer_reply(
  const rcutils_log_location_t *, int, const char *, rcutils_time_point_value_t, const char * format, va_list * args)
{
  char buffer[256];
  std::vsnprintf(buffer, sizeof(buffer), format, *args);
  if (std::string::npos != std::string(buffer).find("timer: 1 + 2 = 3")) {
    timer_reply_logged = true;
  }
}

class FrontendTest : public ::testing::Test
{
protected:
  static void SetUpTestSuite()
  {
    rclcpp::init(0, nullptr);
    rcutils_logging_set_output_handler(note_timer_reply);
  }

  static void TearDownTestSuite()
  {
    rclcpp::shutdown();
  }

  FrontendTest()
  {
    timer_reply_logged = false;
    executor_.add_node(frontend_->get_node_base_interface());
    executor_.add_node(backend_);
    executor_.add_node(caller_);
    frontend_->configure();
    frontend_->activate();
  }

  template <typename PredicateT>
  bool spin_until(PredicateT done)
  {
    const auto deadline = std::chrono::steady_clock::now() + 5s;
    while (!done() && std::chrono::steady_clock::now() < deadline) {
      executor_.spin_some(std::chrono::milliseconds(20));
    }
    return done();
  }

  rclcpp::executors::SingleThreadedExecutor executor_;
  std::shared_ptr<Frontend> frontend_ = std::make_shared<Frontend>();
  std::shared_ptr<Backend> backend_ = std::make_shared<Backend>();
  rclcpp::Node::SharedPtr caller_ = std::make_shared<rclcpp::Node>("caller");
  rclcpp::Client<AddTwoInts>::SharedPtr client_ = caller_->create_client<AddTwoInts>("/frontend/add_two_ints");
};

TEST_F(FrontendTest, TimerCallCompletes)
{
  EXPECT_TRUE(spin_until([] { return timer_reply_logged.load(); }));
}

TEST_F(FrontendTest, ServiceAnswersWithTheResultOfTheBackend)
{
  // The reply to the first call of the timer shows that the frontend and the backend found each other.
  ASSERT_TRUE(spin_until([] { return timer_reply_logged.load(); }));
  ASSERT_TRUE(spin_until([this] { return client_->service_is_ready(); }));
  auto request = std::make_shared<AddTwoInts::Request>();
  request->a = 2;
  request->b = 3;

  auto future = client_->async_send_request(request);

  ASSERT_EQ(rclcpp::FutureReturnCode::SUCCESS, executor_.spin_until_future_complete(future, 5s));
  EXPECT_EQ(5, future.get()->sum);
}

}  // namespace
