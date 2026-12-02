// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
// A request that is pending when a generated lifecycle node deactivates gets no response, and the node serves again after it reactivates.
#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "example_interfaces/srv/add_two_ints.hpp"
#include "gtest/gtest.h"
#include "nodl_runtime_cpp/responder.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rcutils/logging.h"
#include "test_nodl_generators/deferred_services_base.hpp"

using std::chrono_literals::operator""ms;
using std::chrono_literals::operator""s;
using AddTwoInts = example_interfaces::srv::AddTwoInts;
using AddTwoIntsResponder = nodl_runtime_cpp::Responder<AddTwoInts>;

namespace
{

/// The warnings logged while it is alive. Everything logs from the thread that spins the executor.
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

  std::vector<std::string> warnings;

private:
  static void handle(
    const rcutils_log_location_t *,
    int severity,
    const char *,
    rcutils_time_point_value_t,
    const char * format,
    va_list * args)
  {
    if (RCUTILS_LOG_SEVERITY_WARN == severity) {
      char buffer[512];
      va_list copy;
      va_copy(copy, *args);
      std::vsnprintf(buffer, sizeof(buffer), format, copy);
      va_end(copy);
      instance_->warnings.emplace_back(buffer);
    }
  }

  static inline WarningCapture * instance_ = nullptr;
  rcutils_logging_output_handler_t previous_;
};

/// The generated node, whose deferred service asks the backend and answers with its reply.
class Frontend : public DeferredServicesBase
{
public:
  bool backend_is_ready()
  {
    const auto client = cli_backend_add_two_ints_.get();
    return client && client->service_is_ready();
  }

protected:
  void on_add_two_ints(AddTwoInts::Request::SharedPtr request, AddTwoIntsResponder responder) override
  {
    if (const auto client = cli_backend_add_two_ints_.get()) {
      client->async_send_request(request, [responder](rclcpp::Client<AddTwoInts>::SharedFuture future) {
        responder.send_response(*future.get());
      });
    }
  }
};

/// A backend that keeps each request until `release` answers it.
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
        held.emplace_back(AddTwoIntsResponder(service, *header, get_logger()), request);
      });
  }

  void release()
  {
    for (const auto & [responder, request] : held) {
      AddTwoInts::Response response;
      response.sum = request->a + request->b;
      responder.send_response(response);
    }
    held.clear();
  }

  std::vector<std::pair<AddTwoIntsResponder, AddTwoInts::Request::SharedPtr>> held;

private:
  rclcpp::Service<AddTwoInts>::SharedPtr service_;
};

class DeferredServicesTest : public ::testing::Test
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

  DeferredServicesTest()
  {
    executor_.add_node(frontend_->get_node_base_interface());
    executor_.add_node(backend_);
    executor_.add_node(caller_);
    frontend_->configure();
    frontend_->activate();
  }

  template <typename PredicateT>
  bool spin_until(PredicateT done, std::chrono::milliseconds timeout = 5s)
  {
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    while (!done() && std::chrono::steady_clock::now() < deadline) {
      executor_.spin_some(20ms);
    }
    return done();
  }

  /// Send a request to the node, and spin until the backend holds the request that the node forwarded.
  rclcpp::Client<AddTwoInts>::FutureAndRequestId call_and_wait_for_backend(int64_t a, int64_t b)
  {
    EXPECT_TRUE(spin_until([&] { return client_->service_is_ready() && frontend_->backend_is_ready(); }));
    auto request = std::make_shared<AddTwoInts::Request>();
    request->a = a;
    request->b = b;
    auto future = client_->async_send_request(request);
    EXPECT_TRUE(spin_until([&] { return !backend_->held.empty(); }));
    return future;
  }

  /// The service of the node, which its callback group holds only weakly.
  rclcpp::ServiceBase::SharedPtr find_service()
  {
    rclcpp::ServiceBase::SharedPtr found;
    frontend_->get_node_base_interface()->get_default_callback_group()->collect_all_ptrs(
      [](const rclcpp::SubscriptionBase::SharedPtr &) {},
      [&found](const rclcpp::ServiceBase::SharedPtr & service) { found = service; },
      [](const rclcpp::ClientBase::SharedPtr &) {},
      [](const rclcpp::TimerBase::SharedPtr &) {},
      [](const rclcpp::Waitable::SharedPtr &) {});
    return found;
  }

  rclcpp::executors::SingleThreadedExecutor executor_;
  std::shared_ptr<Frontend> frontend_ = std::make_shared<Frontend>();
  std::shared_ptr<HeldBackend> backend_ = std::make_shared<HeldBackend>();
  rclcpp::Node::SharedPtr caller_ = std::make_shared<rclcpp::Node>("caller");
  rclcpp::Client<AddTwoInts>::SharedPtr client_ = caller_->create_client<AddTwoInts>("/deferred_services/add_two_ints");
};

TEST_F(DeferredServicesTest, RequestPendingAtDeactivationGetsNoResponseAndReactivationServesAgain)
{
  WarningCapture capture;
  auto pending = call_and_wait_for_backend(2, 3);
  // The service object outlives the deactivation, as it does while the executor still holds it.
  const auto service = find_service();

  frontend_->deactivate();
  backend_->release();

  // The reply of the backend reaches the node after it deactivated, and the response is dropped although the service object exists.
  EXPECT_TRUE(spin_until([&] { return !capture.warnings.empty(); }));
  spin_until([] { return false; }, 500ms);
  EXPECT_NE(std::future_status::ready, pending.future.wait_for(0s));
  EXPECT_EQ(
    std::vector<std::string>{
      "Dropped the response of service '/deferred_services/add_two_ints', the service no longer exists"},
    capture.warnings);

  EXPECT_NE(nullptr, service);
  frontend_->activate();
  auto next = call_and_wait_for_backend(4, 5);
  backend_->release();
  ASSERT_EQ(rclcpp::FutureReturnCode::SUCCESS, executor_.spin_until_future_complete(next.future, 5s));
  EXPECT_EQ(9, next.future.get()->sum);
}

}  // namespace
