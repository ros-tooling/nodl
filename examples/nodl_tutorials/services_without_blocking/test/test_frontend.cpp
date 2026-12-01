// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
// Runs the frontend on a single-threaded executor against a backend that spins on a thread of its own.
// The tests fail by timeout when a handler waits for the reply of the backend, as the guide describes.
#include <gtest/gtest.h>

#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include "cpp/backend.hpp"
#include "cpp/frontend.hpp"
#include "example_interfaces/srv/add_two_ints.hpp"
#include "nodl_runtime_cpp/responder.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rcutils/logging.h"

namespace
{

using std::chrono_literals::operator""s;
using AddTwoInts = example_interfaces::srv::AddTwoInts;

/// The messages logged while it is alive, as `<severity> <text>`.
class LogCapture
{
public:
  LogCapture()
  {
    instance_ = this;
    previous_ = rcutils_logging_get_output_handler();
    rcutils_logging_set_output_handler(&LogCapture::handle);
  }

  ~LogCapture()
  {
    rcutils_logging_set_output_handler(previous_);
    instance_ = nullptr;
  }

  /// The messages of `severity` that contain `text`.
  std::vector<std::string> messages(int severity, const std::string & text) const
  {
    const std::lock_guard<std::mutex> lock(mutex_);
    std::vector<std::string> found;
    for (const auto & [logged_severity, message] : messages_) {
      if (severity == logged_severity && std::string::npos != message.find(text)) {
        found.push_back(message);
      }
    }
    return found;
  }

private:
  static void handle(
    const rcutils_log_location_t * /*location*/,
    int severity,
    const char * /*name*/,
    rcutils_time_point_value_t /*timestamp*/,
    const char * format,
    va_list * args)
  {
    char buffer[512];
    va_list copy;
    va_copy(copy, *args);
    std::vsnprintf(buffer, sizeof(buffer), format, copy);
    va_end(copy);
    const std::lock_guard<std::mutex> lock(instance_->mutex_);
    instance_->messages_.emplace_back(severity, buffer);
  }

  static inline LogCapture * instance_ = nullptr;
  rcutils_logging_output_handler_t previous_;
  mutable std::mutex mutex_;
  std::vector<std::pair<int, std::string>> messages_;
};

/// A backend that answers the calls of the timer, whose first operand is 1, at once and keeps the other requests until `release`.
class HeldBackend : public rclcpp::Node
{
public:
  HeldBackend()
  : rclcpp::Node("backend")
  {
    service_ = create_service<AddTwoInts>(
      "/backend/add_two_ints",
      [this](
        std::shared_ptr<rclcpp::Service<AddTwoInts>> service,
        std::shared_ptr<rmw_request_id_t> header,
        AddTwoInts::Request::SharedPtr request) {
        nodl_runtime_cpp::Responder<AddTwoInts> responder(service, *header, get_logger());
        if (1 == request->a) {
          answer(responder, *request);
          return;
        }
        const std::lock_guard<std::mutex> lock(mutex_);
        held_.emplace_back(responder, request);
      });
  }

  /// Answer every held request with its sum.
  void release()
  {
    const std::lock_guard<std::mutex> lock(mutex_);
    for (const auto & [responder, request] : held_) {
      answer(responder, *request);
    }
    held_.clear();
  }

private:
  static void answer(const nodl_runtime_cpp::Responder<AddTwoInts> & responder, const AddTwoInts::Request & request)
  {
    AddTwoInts::Response response;
    response.sum = request.a + request.b;
    responder.send_response(response);
  }

  rclcpp::Service<AddTwoInts>::SharedPtr service_;
  std::mutex mutex_;
  std::vector<std::pair<nodl_runtime_cpp::Responder<AddTwoInts>, AddTwoInts::Request::SharedPtr>> held_;
};

class FrontendTest : public ::testing::Test
{
protected:
  static void SetUpTestSuite()
  {
    rclcpp::init(0, nullptr);
  }

  static void TearDownTestSuite()
  {
    rclcpp::shutdown();
  }

  FrontendTest()
  {
    frontend_executor_.add_node(frontend_->get_node_base_interface());
    frontend_executor_.add_node(caller_);
    frontend_->configure();
    frontend_->activate();
  }

  ~FrontendTest() override
  {
    stop_backend();
  }

  /// Spin `backend` on a thread of its own.
  void start_backend(const rclcpp::Node::SharedPtr & backend)
  {
    backend_ = backend;
    backend_executor_.add_node(backend_);
    backend_thread_ = std::thread([this] { backend_executor_.spin(); });
  }

  void stop_backend()
  {
    if (backend_thread_.joinable()) {
      backend_executor_.cancel();
      backend_thread_.join();
    }
  }

  /// Spin the frontend executor until `done` or the timeout.
  template <typename PredicateT>
  bool spin_until(PredicateT done, std::chrono::seconds timeout = 5s)
  {
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    while (!done() && std::chrono::steady_clock::now() < deadline) {
      frontend_executor_.spin_some(std::chrono::milliseconds(50));
    }
    return done();
  }

  bool wait_for_frontend_service()
  {
    return spin_until([this] { return client_->service_is_ready(); });
  }

  /// Spin until the frontend has received a reply of the backend to the call of its timer.
  bool wait_for_backend_reply()
  {
    return spin_until([this] { return !capture_.messages(RCUTILS_LOG_SEVERITY_INFO, "timer: 1 + 2 = 3").empty(); });
  }

  rclcpp::Client<AddTwoInts>::FutureAndRequestId call(int64_t a, int64_t b)
  {
    auto request = std::make_shared<AddTwoInts::Request>();
    request->a = a;
    request->b = b;
    return client_->async_send_request(request);
  }

  rclcpp::Node::SharedPtr backend_;
  std::shared_ptr<Frontend> frontend_ = std::make_shared<Frontend>();
  rclcpp::Node::SharedPtr caller_ = std::make_shared<rclcpp::Node>("caller");
  rclcpp::Client<AddTwoInts>::SharedPtr client_ = caller_->create_client<AddTwoInts>("/frontend/add_two_ints");
  rclcpp::executors::SingleThreadedExecutor frontend_executor_;
  rclcpp::executors::SingleThreadedExecutor backend_executor_;
  std::thread backend_thread_;
  LogCapture capture_;
};

TEST_F(FrontendTest, ServiceAnswersWithTheResultOfTheBackend)
{
  start_backend(std::make_shared<Backend>());
  ASSERT_TRUE(wait_for_frontend_service());
  ASSERT_TRUE(wait_for_backend_reply());

  auto future = call(2, 3);

  ASSERT_EQ(rclcpp::FutureReturnCode::SUCCESS, frontend_executor_.spin_until_future_complete(future.future, 5s));
  EXPECT_EQ(5, future.future.get()->sum);
}

TEST_F(FrontendTest, TimerCallCompletes)
{
  start_backend(std::make_shared<Backend>());

  EXPECT_TRUE(wait_for_backend_reply());
}

TEST_F(FrontendTest, RequestPendingAtDeactivationGetsNoResponseAndReactivationServesAgain)
{
  const auto held = std::make_shared<HeldBackend>();
  start_backend(held);
  ASSERT_TRUE(wait_for_frontend_service());
  ASSERT_TRUE(wait_for_backend_reply());
  auto pending = call(2, 3);
  // The backend holds the request, so the frontend has not answered when the node deactivates.
  spin_until([] { return false; }, 1s);

  // The reply arrives after deactivation, and it is dropped with one warning.
  frontend_->deactivate();
  held->release();

  const auto dropped = [this] { return capture_.messages(RCUTILS_LOG_SEVERITY_WARN, "/frontend/add_two_ints"); };
  EXPECT_TRUE(spin_until([&] { return !dropped().empty(); }));
  spin_until([] { return false; }, 1s);
  ASSERT_EQ(1u, dropped().size());
  EXPECT_EQ(
    "Dropped the response of service '/frontend/add_two_ints', the service no longer exists", dropped().front());
  EXPECT_NE(std::future_status::ready, pending.future.wait_for(std::chrono::seconds(0)));

  frontend_->activate();
  ASSERT_TRUE(wait_for_frontend_service());
  auto next = call(4, 5);
  spin_until([] { return false; }, 1s);
  held->release();
  ASSERT_EQ(rclcpp::FutureReturnCode::SUCCESS, frontend_executor_.spin_until_future_complete(next.future, 5s));
  EXPECT_EQ(9, next.future.get()->sum);
}

}  // namespace
