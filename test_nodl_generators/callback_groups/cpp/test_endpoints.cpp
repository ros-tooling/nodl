// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
#include <atomic>
#include <chrono>
#include <future>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include "example_interfaces/action/fibonacci.hpp"
#include "gtest/gtest.h"
#include "lifecycle_msgs/msg/state.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_action/rclcpp_action.hpp"
#include "test_nodl_generators/callback_endpoints_lifecycle_base.hpp"
#include "test_nodl_generators/callback_endpoints_separate_base.hpp"
#include "test_nodl_generators/callback_endpoints_shared_base.hpp"

using std::chrono_literals::operator""ms;
using std::chrono_literals::operator""s;
using Work = std_msgs::msg::Empty;
using Peer = std_srvs::srv::Trigger;
using Fibonacci = example_interfaces::action::Fibonacci;
using LifecycleState = lifecycle_msgs::msg::State;

namespace
{

// What the `work` handler does while it occupies its callback group.
enum class Mode
{
  Block,  // Wait until the test releases it.
  CallPeer,  // Wait for a service client response.
  CallRemote,  // Wait for an action client result.
};

struct WorkState
{
  explicit WorkState(Mode work_mode)
  : mode(work_mode)
  {}

  const Mode mode;
  std::promise<void> entered;
  std::promise<void> release;
  std::shared_future<void> released = release.get_future().share();
  std::promise<bool> finished;
  std::atomic<int> calls{0};
  std::once_flag release_once;

  void release_work()
  {
    std::call_once(release_once, [this]() { release.set_value(); });
  }
};

// A client member is a shared pointer in a plain node and a gate in a lifecycle node.
template <typename T>
std::shared_ptr<T> endpoint(const std::shared_ptr<T> & pointer)
{
  return pointer;
}

template <typename T>
std::shared_ptr<T> endpoint(const nodl_runtime_cpp::Gated<T> & gate)
{
  return gate.get();
}

template <typename Base>
class Processor : public Base
{
public:
  Processor(const rclcpp::NodeOptions & options, std::shared_ptr<WorkState> state)
  : Base(options)
  , state_(std::move(state))
  {}

  bool peer_ready(std::chrono::seconds timeout)
  {
    const auto client = endpoint(this->cli_peer_);
    return client && client->wait_for_service(timeout);
  }

  bool remote_ready(std::chrono::seconds timeout)
  {
    const auto client = endpoint(this->action_cli_remote_);
    return client && client->wait_for_action_server(timeout);
  }

  // Callback groups the node knows about, with their default group first.
  std::vector<rclcpp::CallbackGroup::SharedPtr> groups()
  {
    std::vector<rclcpp::CallbackGroup::SharedPtr> result{this->get_node_base_interface()->get_default_callback_group()};
    this->get_node_base_interface()->for_each_callback_group([&result](rclcpp::CallbackGroup::SharedPtr group) {
      if (group != result.front()) {
        result.push_back(group);
      }
    });
    return result;
  }

  rclcpp::CallbackGroup::SharedPtr peer_group()
  {
    const auto client = endpoint(this->cli_peer_);
    return find_group([&client](const auto & group) {
      return nullptr != group->find_client_ptrs_if([&client](const auto & candidate) { return candidate == client; });
    });
  }

  rclcpp::CallbackGroup::SharedPtr work_group()
  {
    return find_group([](const auto & group) {
      return nullptr != group->find_subscription_ptrs_if([](const auto & subscription) {
        const std::string topic = subscription->get_topic_name();
        return topic.size() >= 5 && 0 == topic.compare(topic.size() - 5, 5, "/work");
      });
    });
  }

  // The group holding the action server or action client, which register as waitables.
  template <typename ActionEndpoint>
  rclcpp::CallbackGroup::SharedPtr action_group()
  {
    return find_group([](const auto & group) {
      return nullptr != group->find_waitable_ptrs_if([](const auto & waitable) {
        return nullptr != std::dynamic_pointer_cast<ActionEndpoint>(waitable);
      });
    });
  }

private:
  template <typename Predicate>
  rclcpp::CallbackGroup::SharedPtr find_group(Predicate predicate)
  {
    for (const auto & group : groups()) {
      if (predicate(group)) {
        return group;
      }
    }
    return nullptr;
  }

  void on_work(Work::ConstSharedPtr) override
  {
    if (0 == state_->calls.fetch_add(1)) {
      state_->entered.set_value();
    }
    const auto deadline = std::chrono::steady_clock::now() + 1s;
    switch (state_->mode) {
      case Mode::Block:
        state_->released.wait_for(10s);
        break;
      case Mode::CallPeer:
        state_->finished.set_value(call_peer(deadline));
        break;
      case Mode::CallRemote:
        state_->finished.set_value(call_remote(deadline));
        break;
    }
  }

  bool call_peer(std::chrono::steady_clock::time_point deadline)
  {
    auto response = endpoint(this->cli_peer_)->async_send_request(std::make_shared<Peer::Request>());
    return std::future_status::ready == response.wait_until(deadline);
  }

  bool call_remote(std::chrono::steady_clock::time_point deadline)
  {
    const auto client = endpoint(this->action_cli_remote_);
    auto goal = client->async_send_goal(Fibonacci::Goal{});
    if (std::future_status::ready != goal.wait_until(deadline)) {
      return false;
    }
    auto result = client->async_get_result(goal.get());
    return std::future_status::ready == result.wait_until(deadline);
  }

  rclcpp_action::GoalResponse on_count_goal(
    const rclcpp_action::GoalUUID &, std::shared_ptr<const Fibonacci::Goal>) override
  {
    return rclcpp_action::GoalResponse::ACCEPT_AND_EXECUTE;
  }

  rclcpp_action::CancelResponse on_count_cancel(std::shared_ptr<rclcpp_action::ServerGoalHandle<Fibonacci>>) override
  {
    return rclcpp_action::CancelResponse::ACCEPT;
  }

  void on_count_accepted(std::shared_ptr<rclcpp_action::ServerGoalHandle<Fibonacci>> goal_handle) override
  {
    goal_handle->succeed(std::make_shared<Fibonacci::Result>());
  }

  std::shared_ptr<WorkState> state_;
};

class RunningExecutor
{
public:
  explicit RunningExecutor(std::shared_ptr<WorkState> state)
  : executor_(rclcpp::ExecutorOptions(), 4)
  , state_(std::move(state))
  {}

  template <typename Node>
  void start(const std::shared_ptr<Node> & processor, const rclcpp::Node::SharedPtr & driver)
  {
    executor_.add_node(processor->get_node_base_interface());
    executor_.add_node(driver);
    thread_ = std::thread([this]() { executor_.spin(); });
  }

  ~RunningExecutor()
  {
    // A failed assertion must also unblock worker threads before joining.
    state_->release_work();
    executor_.cancel();
    if (thread_.joinable()) {
      thread_.join();
    }
  }

private:
  rclcpp::executors::MultiThreadedExecutor executor_;
  std::shared_ptr<WorkState> state_;
  std::thread thread_;
};

// The driver is a plain node that publishes `work` and plays the remote peer, service and action server.
struct Driver
{
  explicit Driver(const rclcpp::NodeOptions & options)
  : node(std::make_shared<rclcpp::Node>("driver", options))
  , publisher(node->create_publisher<Work>("work", 10))
  , peer(node->create_service<Peer>(
      "peer", [](Peer::Request::SharedPtr, Peer::Response::SharedPtr response) { response->success = true; }))
  , count(rclcpp_action::create_client<Fibonacci>(node, "count"))
  , remote(rclcpp_action::create_server<Fibonacci>(
      node,
      "remote",
      [](const rclcpp_action::GoalUUID &, std::shared_ptr<const Fibonacci::Goal>) {
        return rclcpp_action::GoalResponse::ACCEPT_AND_EXECUTE;
      },
      [](std::shared_ptr<rclcpp_action::ServerGoalHandle<Fibonacci>>) { return rclcpp_action::CancelResponse::ACCEPT; },
      [](std::shared_ptr<rclcpp_action::ServerGoalHandle<Fibonacci>> goal_handle) {
        goal_handle->succeed(std::make_shared<Fibonacci::Result>());
      }))
  {}

  rclcpp::Node::SharedPtr node;
  rclcpp::Publisher<Work>::SharedPtr publisher;
  rclcpp::Service<Peer>::SharedPtr peer;
  rclcpp_action::Client<Fibonacci>::SharedPtr count;
  rclcpp_action::Server<Fibonacci>::SharedPtr remote;
};

class CallbackGroupEndpoints : public testing::Test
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

  // Avoid sharing topics with other ROS integration tests in colcon's parallel run.
  rclcpp::NodeOptions node_options()
  {
    const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
    return rclcpp::NodeOptions().arguments(
      {"--ros-args", "-r", "__ns:=/nodl_callback_endpoints_" + std::to_string(stamp)});
  }

  // Publish `work` once the processor's subscription is matched, and wait for the handler to start.
  template <typename Node>
  void start_work(const std::shared_ptr<Node> & processor, Driver & driver, WorkState & state)
  {
    ASSERT_TRUE(processor->peer_ready(5s));
    ASSERT_TRUE(processor->remote_ready(5s));
    const auto deadline = std::chrono::steady_clock::now() + 5s;
    while (driver.publisher->get_subscription_count() == 0 && std::chrono::steady_clock::now() < deadline) {
      std::this_thread::sleep_for(10ms);
    }
    ASSERT_EQ(driver.publisher->get_subscription_count(), 1u);
    auto entered = state.entered.get_future();
    driver.publisher->publish(Work{});
    ASSERT_EQ(entered.wait_for(5s), std::future_status::ready);
  }

  // The handler waits for a client response, which arrives only when the client has its own group.
  template <typename Node>
  void check_client_wait(
    const std::shared_ptr<Node> & processor, const std::shared_ptr<WorkState> & state, Driver & driver, bool concurrent)
  {
    RunningExecutor running(state);
    running.start(processor, driver.node);
    auto finished = state->finished.get_future();
    ASSERT_NO_FATAL_FAILURE(start_work(processor, driver, *state));
    ASSERT_EQ(finished.wait_for(3s), std::future_status::ready);
    EXPECT_EQ(finished.get(), concurrent);
  }

  // The action server answers a goal while the handler blocks, which holds only when it has its own group.
  template <typename Node>
  void check_action_server(
    const std::shared_ptr<Node> & processor, const std::shared_ptr<WorkState> & state, Driver & driver, bool concurrent)
  {
    RunningExecutor running(state);
    running.start(processor, driver.node);
    ASSERT_NO_FATAL_FAILURE(start_work(processor, driver, *state));
    ASSERT_TRUE(driver.count->wait_for_action_server(5s));
    auto goal = driver.count->async_send_goal(Fibonacci::Goal{});
    const auto wait = concurrent ? 3s : 300ms;
    const auto accepted = goal.wait_for(wait) == std::future_status::ready;
    EXPECT_EQ(accepted, concurrent);
    state->release_work();
    ASSERT_EQ(goal.wait_for(3s), std::future_status::ready);
    auto goal_handle = goal.get();
    ASSERT_NE(goal_handle, nullptr);
    auto result = driver.count->async_get_result(goal_handle);
    ASSERT_EQ(result.wait_for(3s), std::future_status::ready);
    EXPECT_EQ(result.get().code, rclcpp_action::ResultCode::SUCCEEDED);
  }

  // Run a check against a plain processor of the given base.
  template <typename Base, typename Check>
  void with_processor(Mode mode, Check check)
  {
    auto state = std::make_shared<WorkState>(mode);
    auto options = node_options();
    auto processor = std::make_shared<Processor<Base>>(options, state);
    Driver driver(options);
    check(processor, state, driver);
  }
};

TEST_F(CallbackGroupEndpoints, ClientInSeparateGroupReceivesResponseWhileHandlerWaits)
{
  with_processor<CallbackEndpointsSeparateBase>(Mode::CallPeer, [this](auto & processor, auto & state, auto & driver) {
    check_client_wait(processor, state, driver, true);
  });
}

TEST_F(CallbackGroupEndpoints, ClientInSharedGroupCannotReceiveResponseWhileHandlerWaits)
{
  with_processor<CallbackEndpointsSharedBase>(Mode::CallPeer, [this](auto & processor, auto & state, auto & driver) {
    check_client_wait(processor, state, driver, false);
  });
}

TEST_F(CallbackGroupEndpoints, ActionClientInSeparateGroupReceivesResultWhileHandlerWaits)
{
  with_processor<CallbackEndpointsSeparateBase>(
    Mode::CallRemote,
    [this](auto & processor, auto & state, auto & driver) { check_client_wait(processor, state, driver, true); });
}

TEST_F(CallbackGroupEndpoints, ActionClientInSharedGroupCannotReceiveResultWhileHandlerWaits)
{
  with_processor<CallbackEndpointsSharedBase>(Mode::CallRemote, [this](auto & processor, auto & state, auto & driver) {
    check_client_wait(processor, state, driver, false);
  });
}

TEST_F(CallbackGroupEndpoints, ActionServerInSeparateGroupFinishesGoalWhileHandlerBlocks)
{
  with_processor<CallbackEndpointsSeparateBase>(Mode::Block, [this](auto & processor, auto & state, auto & driver) {
    check_action_server(processor, state, driver, true);
  });
}

TEST_F(CallbackGroupEndpoints, ActionServerInSharedGroupWaitsForHandler)
{
  with_processor<CallbackEndpointsSharedBase>(Mode::Block, [this](auto & processor, auto & state, auto & driver) {
    check_action_server(processor, state, driver, false);
  });
}

// Inspect actual endpoint registration, independently of executor timing.
TEST_F(CallbackGroupEndpoints, SeparateGroupsRegisterEveryEndpointApartFromTheDefault)
{
  auto processor = std::make_shared<Processor<CallbackEndpointsSeparateBase>>(
    node_options(), std::make_shared<WorkState>(Mode::Block));
  const auto default_group = processor->groups().front();
  const auto work = processor->work_group();
  const auto peer = processor->peer_group();
  ASSERT_NE(work, nullptr);
  ASSERT_NE(peer, nullptr);
  EXPECT_NE(work, default_group);
  EXPECT_NE(peer, default_group);
  EXPECT_NE(work, peer);
  const auto serving = processor->action_group<rclcpp_action::ServerBase>();
  const auto calling = processor->action_group<rclcpp_action::ClientBase>();
  ASSERT_NE(serving, nullptr);
  ASSERT_NE(calling, nullptr);
  for (const auto & group : {serving, calling}) {
    EXPECT_NE(group, default_group);
    EXPECT_NE(group, work);
    EXPECT_NE(group, peer);
  }
  EXPECT_NE(serving, calling);
}

TEST_F(CallbackGroupEndpoints, SharedGroupRegistersEveryEndpointTogether)
{
  auto processor =
    std::make_shared<Processor<CallbackEndpointsSharedBase>>(node_options(), std::make_shared<WorkState>(Mode::Block));
  const auto work = processor->work_group();
  ASSERT_NE(work, nullptr);
  EXPECT_NE(work, processor->groups().front());
  EXPECT_EQ(processor->peer_group(), work);
  EXPECT_EQ(processor->action_group<rclcpp_action::ServerBase>(), work);
  EXPECT_EQ(processor->action_group<rclcpp_action::ClientBase>(), work);
}

TEST_F(CallbackGroupEndpoints, LifecycleClientsKeepTheirGroupsAcrossTransitions)
{
  auto state = std::make_shared<WorkState>(Mode::CallPeer);
  auto options = node_options();
  auto processor = std::make_shared<Processor<CallbackEndpointsLifecycleBase>>(options, state);
  Driver driver(options);
  const auto serving = processor->action_group<rclcpp_action::ServerBase>();
  const auto calling = processor->action_group<rclcpp_action::ClientBase>();
  ASSERT_NE(serving, nullptr);
  ASSERT_NE(calling, nullptr);
  EXPECT_NE(serving, calling);
  ASSERT_EQ(processor->configure().id(), LifecycleState::PRIMARY_STATE_INACTIVE);
  ASSERT_EQ(processor->activate().id(), LifecycleState::PRIMARY_STATE_ACTIVE);
  const auto peer = processor->peer_group();
  ASSERT_NE(peer, nullptr);
  EXPECT_NE(peer, processor->groups().front());
  ASSERT_EQ(processor->deactivate().id(), LifecycleState::PRIMARY_STATE_INACTIVE);
  ASSERT_EQ(processor->activate().id(), LifecycleState::PRIMARY_STATE_ACTIVE);
  EXPECT_EQ(processor->peer_group(), peer);
  EXPECT_EQ(processor->action_group<rclcpp_action::ServerBase>(), serving);
  EXPECT_EQ(processor->action_group<rclcpp_action::ClientBase>(), calling);
  check_client_wait(processor, state, driver, true);
}

}  // namespace
