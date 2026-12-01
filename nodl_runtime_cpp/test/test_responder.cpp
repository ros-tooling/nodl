// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
#include <gtest/gtest.h>

#include <atomic>
#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <future>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <vector>

#include "nodl_runtime_cpp/lifecycle_node.hpp"
#include "nodl_runtime_cpp/managed.hpp"
#include "nodl_runtime_cpp/responder.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rcutils/logging.h"
#include "std_srvs/srv/trigger.hpp"

namespace
{

using std::chrono_literals::operator""ms;
using std::chrono_literals::operator""s;
using Trigger = std_srvs::srv::Trigger;
using TriggerResponder = nodl_runtime_cpp::Responder<Trigger>;

/// The warnings logged while it is alive.
class WarningCapture
{
public:
  WarningCapture()
  {
    instance_ = this;
    previous_ = rcutils_logging_get_output_handler();
    rcutils_logging_set_output_handler(&WarningCapture::handle);
  }

  ~WarningCapture()
  {
    rcutils_logging_set_output_handler(previous_);
    instance_ = nullptr;
  }

  std::vector<std::string> warnings() const
  {
    const std::lock_guard<std::mutex> lock(mutex_);
    return warnings_;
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
    if (RCUTILS_LOG_SEVERITY_WARN != severity) {
      return;
    }
    char buffer[512];
    va_list copy;
    va_copy(copy, *args);
    std::vsnprintf(buffer, sizeof(buffer), format, copy);
    va_end(copy);
    const std::lock_guard<std::mutex> lock(instance_->mutex_);
    instance_->warnings_.emplace_back(buffer);
  }

  static inline WarningCapture * instance_ = nullptr;
  rcutils_logging_output_handler_t previous_;
  mutable std::mutex mutex_;
  std::vector<std::string> warnings_;
};

/// A node whose `serve` service keeps the responder of each request instead of answering it.
class ServerNode : public rclcpp::Node
{
public:
  ServerNode()
  : rclcpp::Node("responder_server")
  {
    start();
  }

  /// Create the service.
  void start()
  {
    service_ = create_service<Trigger>(
      "serve",
      [this](
        std::shared_ptr<rclcpp::Service<Trigger>> service,
        std::shared_ptr<rmw_request_id_t> header,
        Trigger::Request::SharedPtr /*request*/) {
        responder =
          std::make_unique<TriggerResponder>(service, *header, get_logger(), [this] { return closed.load(); });
        service_ref = service;
      });
  }

  /// Destroy the service.
  void stop()
  {
    service_.reset();
  }

  std::unique_ptr<TriggerResponder> responder;
  std::atomic<bool> closed{false};
  std::weak_ptr<rclcpp::Service<Trigger>> service_ref;

private:
  rclcpp::Service<Trigger>::SharedPtr service_;
};

/// A lifecycle node whose managed service keeps the responder of each request, closed by the node.
class LifecycleServerNode : public nodl_runtime_cpp::LifecycleNode
{
public:
  LifecycleServerNode()
  : nodl_runtime_cpp::LifecycleNode("lifecycle_responder_server")
  {}

  std::unique_ptr<TriggerResponder> responder;
  /// A strong reference to the service that outlives its deactivation.
  std::shared_ptr<rclcpp::Service<Trigger>> strong_service;

private:
  nodl_runtime_cpp::Managed<rclcpp::Service<Trigger>> service_{
    *this, [this] {
      return create_service<Trigger>(
        "lifecycle_serve",
        [this](
          std::shared_ptr<rclcpp::Service<Trigger>> service,
          std::shared_ptr<rmw_request_id_t> header,
          Trigger::Request::SharedPtr /*request*/) {
          strong_service = service;
          responder = std::make_unique<TriggerResponder>(service, *header, get_logger(), closed_after_now());
        });
    }};
};

class ResponderTest : public ::testing::Test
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

  ResponderTest()
  {
    executor_.add_node(server_);
    executor_.add_node(client_node_);
  }

  /// Send a request and spin until the server holds its responder.
  rclcpp::Client<Trigger>::FutureAndRequestId call()
  {
    EXPECT_TRUE(client_->wait_for_service(5s));
    auto future = client_->async_send_request(std::make_shared<Trigger::Request>());
    server_->responder.reset();
    spin_until([this] { return nullptr != server_->responder; });
    return future;
  }

  template <typename PredicateT>
  void spin_until(PredicateT done, std::chrono::milliseconds timeout = 5s)
  {
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    while (!done() && std::chrono::steady_clock::now() < deadline) {
      executor_.spin_some(50ms);
    }
  }

  static Trigger::Response answer(const std::string & message)
  {
    Trigger::Response response;
    response.success = true;
    response.message = message;
    return response;
  }

  rclcpp::executors::SingleThreadedExecutor executor_;
  std::shared_ptr<ServerNode> server_ = std::make_shared<ServerNode>();
  rclcpp::Node::SharedPtr client_node_ = std::make_shared<rclcpp::Node>("responder_client");
  rclcpp::Client<Trigger>::SharedPtr client_ = client_node_->create_client<Trigger>("serve");
};

TEST_F(ResponderTest, ResponseReachesTheCaller)
{
  auto future = call();

  server_->responder->send_response(answer("later"));

  ASSERT_EQ(rclcpp::FutureReturnCode::SUCCESS, executor_.spin_until_future_complete(future.future, 5s));
  EXPECT_EQ("later", future.future.get()->message);
}

TEST_F(ResponderTest, SecondSendThrows)
{
  auto future = call();
  server_->responder->send_response(answer("first"));

  EXPECT_THROW(server_->responder->send_response(answer("second")), std::logic_error);

  ASSERT_EQ(rclcpp::FutureReturnCode::SUCCESS, executor_.spin_until_future_complete(future.future, 5s));
  EXPECT_EQ("first", future.future.get()->message);
}

TEST_F(ResponderTest, CopiesShareOneState)
{
  auto future = call();
  const TriggerResponder copy = *server_->responder;
  server_->responder.reset();

  copy.send_response(answer("from copy"));
  const TriggerResponder another = copy;

  EXPECT_THROW(another.send_response(answer("again")), std::logic_error);
  ASSERT_EQ(rclcpp::FutureReturnCode::SUCCESS, executor_.spin_until_future_complete(future.future, 5s));
  EXPECT_EQ("from copy", future.future.get()->message);
}

TEST_F(ResponderTest, SendAfterTheServiceIsDestroyedDropsTheResponse)
{
  WarningCapture capture;
  auto future = call();
  server_->stop();

  EXPECT_NO_THROW(server_->responder->send_response(answer("too late")));

  spin_until([] { return false; }, 300ms);
  EXPECT_NE(std::future_status::ready, future.future.wait_for(0s));
  ASSERT_EQ(1u, capture.warnings().size());
  EXPECT_EQ("Dropped the response of service '/serve', the service no longer exists", capture.warnings().front());
}

TEST_F(ResponderTest, SendToAClosedHandleDropsTheResponseWhileTheServiceExists)
{
  WarningCapture capture;
  auto future = call();
  server_->closed = true;

  EXPECT_NO_THROW(server_->responder->send_response(answer("closed")));

  spin_until([] { return false; }, 300ms);
  EXPECT_NE(std::future_status::ready, future.future.wait_for(0s));
  ASSERT_EQ(1u, capture.warnings().size());
  EXPECT_EQ("Dropped the response of service '/serve', the service no longer exists", capture.warnings().front());
}

TEST_F(ResponderTest, ResponderOfADeactivatedLifecycleNodeDropsTheResponseWhileTheServiceIsHeld)
{
  WarningCapture capture;
  auto lifecycle_server = std::make_shared<LifecycleServerNode>();
  executor_.add_node(lifecycle_server->get_node_base_interface());
  lifecycle_server->configure();
  lifecycle_server->activate();
  auto lifecycle_client = client_node_->create_client<Trigger>("lifecycle_serve");
  ASSERT_TRUE(lifecycle_client->wait_for_service(5s));
  auto future = lifecycle_client->async_send_request(std::make_shared<Trigger::Request>());
  spin_until([&] { return nullptr != lifecycle_server->responder; });
  ASSERT_NE(nullptr, lifecycle_server->responder);

  lifecycle_server->deactivate();

  // The strong reference keeps the service object alive, and the response is dropped all the same.
  ASSERT_NE(nullptr, lifecycle_server->strong_service);
  EXPECT_NO_THROW(lifecycle_server->responder->send_response(answer("after deactivation")));
  spin_until([] { return false; }, 300ms);
  EXPECT_NE(std::future_status::ready, future.future.wait_for(0s));
  ASSERT_EQ(1u, capture.warnings().size());
  EXPECT_EQ(
    "Dropped the response of service '/lifecycle_serve', the service no longer exists", capture.warnings().front());
}

TEST_F(ResponderTest, DoesNotKeepTheServiceAlive)
{
  call();

  server_->stop();

  EXPECT_TRUE(server_->service_ref.expired());
}

TEST_F(ResponderTest, UnansweredRequestLogsOneWarningWhenTheLastCopyIsDestroyed)
{
  WarningCapture capture;
  call();
  auto copy = std::make_unique<TriggerResponder>(*server_->responder);
  server_->responder.reset();
  EXPECT_TRUE(capture.warnings().empty());

  copy.reset();

  ASSERT_EQ(1u, capture.warnings().size());
  EXPECT_EQ("Dropped the request of service '/serve', no response was sent", capture.warnings().front());
}

TEST_F(ResponderTest, AnsweredRequestLogsNoWarning)
{
  WarningCapture capture;
  call();
  server_->responder->send_response(answer("done"));

  server_->responder.reset();

  EXPECT_TRUE(capture.warnings().empty());
}

}  // namespace
