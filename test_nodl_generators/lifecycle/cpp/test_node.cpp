// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
#include <gtest/gtest.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <future>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <type_traits>
#include <vector>

#include "example_interfaces/action/fibonacci.hpp"
#include "lifecycle_msgs/msg/state.hpp"
#include "lifecycle_msgs/msg/transition.hpp"
#include "lifecycle_msgs/srv/change_state.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_action/rclcpp_action.hpp"
#include "std_srvs/srv/trigger.hpp"
#include "test_nodl_generators/cpp_lifecycle_node_base.hpp"

namespace
{

using std::chrono_literals::operator""ms;
using lifecycle_msgs::msg::State;
using lifecycle_msgs::msg::Transition;

const std::chrono::seconds TIMEOUT(10);
const char NODE_NAME[] = "cpp_lifecycle_node";

using Fibonacci = example_interfaces::action::Fibonacci;

/// Implements only what the generated base requires, records what the subscriptions receive, answers the service,
/// and calls the ping service from `handle_activate`.
class TestNode : public CppLifecycleNodeBase
{
  static_assert(
    std::is_base_of_v<nodl_runtime_cpp::LifecycleNode, CppLifecycleNodeBase>,
    "the lifecycle base class is the nodl runtime base class");

  static_assert(
    std::is_same_v<decltype(pub_status_), rclcpp_lifecycle::LifecyclePublisher<std_msgs::msg::String>::SharedPtr>,
    "publisher_type selects the publisher class template");

public:
  bool publisher_activated() const
  {
    return pub_status_->is_activated();
  }

  /// The gain parameter, as the node sees it now.
  double gain() const
  {
    return params()->gain;
  }

  /// The gain values the update hook was called with.
  std::vector<double> hook_gains() const
  {
    const std::lock_guard<std::mutex> lock(hook_mutex_);
    return hook_gains_;
  }

  /// The service client member, as handed out now.
  rclcpp::Client<std_srvs::srv::Trigger>::SharedPtr ping_client() const
  {
    return cli_ping_.get();
  }

  /// The action client member, as handed out now.
  rclcpp_action::Client<Fibonacci>::SharedPtr count_client() const
  {
    return action_cli_count_.get();
  }

  /// Whether the ping client was handed out in `handle_activate`.
  std::atomic<bool> ping_client_in_activate{false};
  std::atomic<int> ping_responses{0};
  std::atomic<int> cmd_vel_received{0};
  std::atomic<int> latched_received{0};
  /// The node's state when the latched sample was executed.
  std::atomic<int> state_of_latched_sample{-1};

protected:
  void handle_parameter_update(const cpp_lifecycle_node_base::Params & updated) override
  {
    const std::lock_guard<std::mutex> lock(hook_mutex_);
    hook_gains_.push_back(updated.gain);
  }

  CallbackReturn handle_activate(const rclcpp_lifecycle::State & /*previous_state*/) override
  {
    if (auto client = cli_ping_.get()) {
      ping_client_in_activate = true;
      client->async_send_request(
        std::make_shared<std_srvs::srv::Trigger::Request>(),
        [this](rclcpp::Client<std_srvs::srv::Trigger>::SharedFuture) { ++ping_responses; });
    }
    return CallbackReturn::SUCCESS;
  }

  void on_cmd_vel(geometry_msgs::msg::Twist::ConstSharedPtr /*msg*/) override
  {
    ++cmd_vel_received;
  }

  void on_latched(std_msgs::msg::String::ConstSharedPtr /*msg*/) override
  {
    state_of_latched_sample = get_current_state().id();
    ++latched_received;
  }

  void on_trigger(
    std_srvs::srv::Trigger::Request::SharedPtr /*request*/,
    std_srvs::srv::Trigger::Response::SharedPtr response) override
  {
    response->success = true;
  }

private:
  mutable std::mutex hook_mutex_;
  std::vector<double> hook_gains_;
};

/// Spins the node and a peer on a background thread, and requests transitions through the lifecycle service.
class GeneratedLifecycleNode : public ::testing::Test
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

  void SetUp() override
  {
    executor_.add_node(node_->get_node_base_interface());
    executor_.add_node(peer_);
    spinner_ = std::thread([this] { executor_.spin(); });
    ASSERT_TRUE(change_client_->wait_for_service(TIMEOUT));
  }

  void TearDown() override
  {
    executor_.cancel();
    spinner_.join();
  }

  /// Requests a transition, so it does not overlap the callbacks of the node.
  bool change_state(uint8_t transition_id)
  {
    auto request = std::make_shared<lifecycle_msgs::srv::ChangeState::Request>();
    request->transition.id = transition_id;
    auto response = change_client_->async_send_request(request);
    return std::future_status::ready == response.future.wait_for(TIMEOUT) && response.future.get()->success;
  }

  /// Polls until the condition holds or the timeout passes, and returns whether it holds.
  template <typename PredicateT>
  static bool wait_for(PredicateT predicate, std::chrono::milliseconds timeout = TIMEOUT)
  {
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    while (!predicate() && std::chrono::steady_clock::now() < deadline) {
      std::this_thread::sleep_for(5ms);
    }
    return predicate();
  }

  /// Lets something that should not happen happen.
  static void wait_for_a_while()
  {
    std::this_thread::sleep_for(300ms);
  }

  static bool has_endpoint_of_node(const std::vector<rclcpp::TopicEndpointInfo> & endpoints)
  {
    return std::any_of(
      endpoints.begin(), endpoints.end(), [](const auto & endpoint) { return NODE_NAME == endpoint.node_name(); });
  }

  bool graph_has_publisher(const std::string & topic)
  {
    return has_endpoint_of_node(peer_->get_publishers_info_by_topic(topic));
  }

  bool graph_has_subscription(const std::string & topic)
  {
    return has_endpoint_of_node(peer_->get_subscriptions_info_by_topic(topic));
  }

  bool graph_has_service(const std::string & name)
  {
    return 0 != peer_->get_service_names_and_types_by_node(NODE_NAME, "/").count(name);
  }

  /// Calls the trigger service, and returns whether the node answered within the timeout.
  bool trigger_answers(std::chrono::milliseconds timeout = TIMEOUT)
  {
    auto response = trigger_client_->async_send_request(std::make_shared<std_srvs::srv::Trigger::Request>());
    return std::future_status::ready == response.future.wait_for(timeout) && response.future.get()->success;
  }

  std::shared_ptr<TestNode> node_ = std::make_shared<TestNode>();
  std::shared_ptr<rclcpp::Node> peer_ = std::make_shared<rclcpp::Node>("peer_node");
  rclcpp::Client<lifecycle_msgs::srv::ChangeState>::SharedPtr change_client_ =
    peer_->create_client<lifecycle_msgs::srv::ChangeState>("/cpp_lifecycle_node/change_state");
  rclcpp::Client<std_srvs::srv::Trigger>::SharedPtr trigger_client_ =
    peer_->create_client<std_srvs::srv::Trigger>("/trigger");
  std::atomic<int> ping_requests_{0};
  rclcpp::Service<std_srvs::srv::Trigger>::SharedPtr ping_server_ = peer_->create_service<std_srvs::srv::Trigger>(
    "/ping", [this](std_srvs::srv::Trigger::Request::SharedPtr, std_srvs::srv::Trigger::Response::SharedPtr response) {
      ++ping_requests_;
      response->success = true;
    });
  rclcpp_action::Server<Fibonacci>::SharedPtr count_server_ = rclcpp_action::create_server<Fibonacci>(
    peer_,
    "/count",
    [](const rclcpp_action::GoalUUID &, std::shared_ptr<const Fibonacci::Goal>) {
      return rclcpp_action::GoalResponse::ACCEPT_AND_EXECUTE;
    },
    [](std::shared_ptr<rclcpp_action::ServerGoalHandle<Fibonacci>>) { return rclcpp_action::CancelResponse::ACCEPT; },
    [](std::shared_ptr<rclcpp_action::ServerGoalHandle<Fibonacci>> goal_handle) {
      goal_handle->succeed(std::make_shared<Fibonacci::Result>());
    });
  rclcpp::executors::SingleThreadedExecutor executor_;
  std::thread spinner_;
};

TEST_F(GeneratedLifecycleNode, SubscriptionsAppearInTheGraphOnlyWhileActive)
{
  ASSERT_TRUE(wait_for([this] { return graph_has_publisher("/cpp_lifecycle_node/transition_event"); }));
  EXPECT_FALSE(graph_has_subscription("/cmd_vel"));
  EXPECT_FALSE(graph_has_subscription("/latched"));

  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  wait_for_a_while();
  EXPECT_FALSE(graph_has_subscription("/cmd_vel"));
  EXPECT_FALSE(graph_has_subscription("/latched"));

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  EXPECT_TRUE(wait_for([this] { return graph_has_subscription("/cmd_vel") && graph_has_subscription("/latched"); }));

  ASSERT_TRUE(change_state(Transition::TRANSITION_DEACTIVATE));
  EXPECT_TRUE(wait_for([this] { return !graph_has_subscription("/cmd_vel") && !graph_has_subscription("/latched"); }));

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  EXPECT_TRUE(wait_for([this] { return graph_has_subscription("/cmd_vel") && graph_has_subscription("/latched"); }));
}

TEST_F(GeneratedLifecycleNode, ServiceServerIsServedOnlyWhileActive)
{
  ASSERT_TRUE(wait_for([this] { return graph_has_service("/cpp_lifecycle_node/get_state"); }));
  EXPECT_FALSE(graph_has_service("/trigger"));

  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  wait_for_a_while();
  EXPECT_FALSE(graph_has_service("/trigger"));
  EXPECT_FALSE(trigger_client_->service_is_ready());

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  ASSERT_TRUE(wait_for([this] { return graph_has_service("/trigger"); }));
  ASSERT_TRUE(trigger_client_->wait_for_service(TIMEOUT));
  EXPECT_TRUE(trigger_answers());

  ASSERT_TRUE(change_state(Transition::TRANSITION_DEACTIVATE));
  EXPECT_TRUE(wait_for([this] { return !graph_has_service("/trigger"); }));
  EXPECT_TRUE(wait_for([this] { return !trigger_client_->service_is_ready(); }));

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  EXPECT_TRUE(wait_for([this] { return graph_has_service("/trigger"); }));
  ASSERT_TRUE(trigger_client_->wait_for_service(TIMEOUT));
  EXPECT_TRUE(trigger_answers());
}

TEST_F(GeneratedLifecycleNode, ServiceClientIsHandedOutOnlyWhileActive)
{
  EXPECT_EQ(nullptr, node_->ping_client());

  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  EXPECT_EQ(nullptr, node_->ping_client());
  EXPECT_FALSE(node_->ping_client_in_activate);

  // The client is handed out in handle_activate, and its call reaches the server.
  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  EXPECT_NE(nullptr, node_->ping_client());
  EXPECT_TRUE(node_->ping_client_in_activate);
  EXPECT_TRUE(wait_for([this] { return 1 == ping_requests_ && 1 == node_->ping_responses; }));

  ASSERT_TRUE(change_state(Transition::TRANSITION_DEACTIVATE));
  EXPECT_EQ(nullptr, node_->ping_client());

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  EXPECT_NE(nullptr, node_->ping_client());
  EXPECT_TRUE(wait_for([this] { return 2 == ping_requests_ && 2 == node_->ping_responses; }));
}

TEST_F(GeneratedLifecycleNode, ActionClientSendsGoalsOnlyWhileActive)
{
  EXPECT_EQ(nullptr, node_->count_client());

  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  EXPECT_EQ(nullptr, node_->count_client());

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  auto client = node_->count_client();
  ASSERT_NE(nullptr, client);
  ASSERT_TRUE(client->wait_for_action_server(TIMEOUT));
  auto accepted = client->async_send_goal(Fibonacci::Goal{});
  ASSERT_EQ(std::future_status::ready, accepted.wait_for(TIMEOUT));
  auto goal_handle = accepted.get();
  ASSERT_NE(nullptr, goal_handle);
  auto result = client->async_get_result(goal_handle);
  ASSERT_EQ(std::future_status::ready, result.wait_for(TIMEOUT));
  EXPECT_EQ(rclcpp_action::ResultCode::SUCCEEDED, result.get().code);

  ASSERT_TRUE(change_state(Transition::TRANSITION_DEACTIVATE));
  EXPECT_EQ(nullptr, node_->count_client());
}

TEST_F(GeneratedLifecycleNode, PublishersAndLifecycleServicesExistInEveryState)
{
  // The publisher is a lifecycle publisher that exists from construction, and the lifecycle services do too.
  ASSERT_TRUE(
    wait_for([this] { return graph_has_publisher("/status") && graph_has_service("/cpp_lifecycle_node/get_state"); }));
  EXPECT_FALSE(node_->publisher_activated());

  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  EXPECT_TRUE(node_->publisher_activated());

  ASSERT_TRUE(change_state(Transition::TRANSITION_DEACTIVATE));
  EXPECT_FALSE(node_->publisher_activated());
  EXPECT_TRUE(graph_has_publisher("/status"));
  EXPECT_TRUE(graph_has_service("/cpp_lifecycle_node/get_state"));
}

TEST_F(GeneratedLifecycleNode, LatchedSampleFromBeforeConfigureArrivesAfterActivation)
{
  // The sample is published before the node configures, and the node is spinning the whole time.
  auto latched = peer_->create_publisher<std_msgs::msg::String>("latched", rclcpp::QoS(1).reliable().transient_local());
  latched->publish(std_msgs::msg::String());
  ASSERT_TRUE(wait_for([this] { return graph_has_publisher("/cpp_lifecycle_node/transition_event"); }));

  wait_for_a_while();
  EXPECT_EQ(0, node_->latched_received);
  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  wait_for_a_while();
  EXPECT_EQ(0, node_->latched_received);

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  EXPECT_TRUE(wait_for([this] { return 0 != node_->latched_received; }));
  wait_for_a_while();
  EXPECT_EQ(1, node_->latched_received);
  EXPECT_EQ(State::PRIMARY_STATE_ACTIVE, node_->state_of_latched_sample);

  // Activating again creates a new subscription, which gets the latched sample again.
  ASSERT_TRUE(change_state(Transition::TRANSITION_DEACTIVATE));
  wait_for_a_while();
  EXPECT_EQ(1, node_->latched_received);
  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  EXPECT_TRUE(wait_for([this] { return 2 == node_->latched_received; }));
}

TEST_F(GeneratedLifecycleNode, SubscriptionReceivesOnlyWhileActive)
{
  auto cmd_vel = peer_->create_publisher<geometry_msgs::msg::Twist>("cmd_vel", rclcpp::QoS(1).best_effort());
  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  cmd_vel->publish(geometry_msgs::msg::Twist{});
  wait_for_a_while();
  EXPECT_EQ(0, node_->cmd_vel_received);

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  ASSERT_TRUE(wait_for([&] { return 0 != cmd_vel->get_subscription_count(); }));
  cmd_vel->publish(geometry_msgs::msg::Twist{});
  EXPECT_TRUE(wait_for([this] { return 1 == node_->cmd_vel_received; }));

  ASSERT_TRUE(change_state(Transition::TRANSITION_DEACTIVATE));
  ASSERT_TRUE(wait_for([&] { return 0 == cmd_vel->get_subscription_count(); }));
  cmd_vel->publish(geometry_msgs::msg::Twist{});
  wait_for_a_while();
  EXPECT_EQ(1, node_->cmd_vel_received);
}

TEST_F(GeneratedLifecycleNode, ShutdownFromActiveDestroysTheSubscriptions)
{
  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  ASSERT_TRUE(wait_for([this] { return graph_has_subscription("/cmd_vel"); }));

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVE_SHUTDOWN));

  EXPECT_TRUE(wait_for([this] { return !graph_has_subscription("/cmd_vel") && !graph_has_subscription("/latched"); }));
}

TEST_F(GeneratedLifecycleNode, ParametersAreCurrentInEveryState)
{
  EXPECT_DOUBLE_EQ(1.0, node_->gain());

  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("gain", 2.0)).successful);
  EXPECT_DOUBLE_EQ(2.0, node_->gain());

  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("gain", 3.0)).successful);
  EXPECT_DOUBLE_EQ(3.0, node_->gain());
}

TEST_F(GeneratedLifecycleNode, ParameterUpdateHookRunsOnlyWhileInactiveOrActive)
{
  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("gain", 2.0)).successful);
  EXPECT_TRUE(node_->hook_gains().empty());
  EXPECT_DOUBLE_EQ(2.0, node_->gain());

  ASSERT_TRUE(change_state(Transition::TRANSITION_CONFIGURE));
  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("gain", 3.0)).successful);
  EXPECT_EQ((std::vector<double>{3.0}), node_->hook_gains());

  ASSERT_TRUE(change_state(Transition::TRANSITION_ACTIVATE));
  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("gain", 4.0)).successful);
  EXPECT_EQ((std::vector<double>{3.0, 4.0}), node_->hook_gains());

  ASSERT_TRUE(change_state(Transition::TRANSITION_DEACTIVATE));
  ASSERT_TRUE(change_state(Transition::TRANSITION_CLEANUP));
  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("gain", 5.0)).successful);
  EXPECT_EQ((std::vector<double>{3.0, 4.0}), node_->hook_gains());
  EXPECT_DOUBLE_EQ(5.0, node_->gain());
}

}  // namespace
