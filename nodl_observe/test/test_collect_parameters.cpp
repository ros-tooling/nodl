// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
//
// Degradation test for collect_parameters (the one part of observation that
// contacts the target node).  Ports test_observe.py::TestParameterDegradation.
// Unlike the pure pairing logic in test_parameters.cpp, this needs a live rclcpp
// context + executor, so it lives in its own gtest: the graceful-degradation
// contract is that an unresponsive / absent target yields empty arrays and a
// logged warning, never an exception.

#include <gtest/gtest.h>

#include <chrono>
#include <map>
#include <memory>
#include <string>
#include <utility>

#include "nodl_observe/parameters.hpp"
#include "rcl_interfaces/msg/parameter_type.hpp"
#include "rclcpp/rclcpp.hpp"

using namespace std::chrono_literals;  // NOLINT(build/namespaces)

TEST(CollectParameters, AbsentTargetDegradesToEmpty)
{
  auto node = std::make_shared<rclcpp::Node>("_nodl_observe_param_degradation_test");
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node->get_node_base_interface());

  // No node provides parameter services for this FQN, so the client never
  // becomes ready within the short ceiling -> the graceful-degradation path
  // returns empty arrays (with a logged warning) rather than throwing.
  const auto [descriptors, values] =
    nodl_observe::collect_parameters(*node, executor, "/nodl_observe_absent_target", 0.3s);

  EXPECT_TRUE(descriptors.empty());
  EXPECT_TRUE(values.empty());

  executor.remove_node(node->get_node_base_interface());
}

TEST(CollectParameters, ZeroTimeoutDegradesToEmpty)
{
  auto node = std::make_shared<rclcpp::Node>("_nodl_observe_param_zero_timeout_test");
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node->get_node_base_interface());

  // A non-positive remaining budget must short-circuit to empty, never block.
  const auto [descriptors, values] = nodl_observe::collect_parameters(*node, executor, "/any_target", 0.0s);

  EXPECT_TRUE(descriptors.empty());
  EXPECT_TRUE(values.empty());

  executor.remove_node(node->get_node_base_interface());
}

TEST(CollectParameters, UnsetParameterDoesNotHideTheOthers)
{
  using rcl_interfaces::msg::ParameterType;

  // GetParameters answers a request for all names with no values at all
  // when one of them is declared but unset (ros2/rclcpp#3470).
  auto target = std::make_shared<rclcpp::Node>("_nodl_observe_unset_param_target");
  target->declare_parameter("gain", 1.5);
  target->declare_parameter("frame_id", std::string("base_link"));
  target->declare_parameter("unset", rclcpp::ParameterType::PARAMETER_STRING);

  auto node = std::make_shared<rclcpp::Node>("_nodl_observe_unset_param_test");
  rclcpp::executors::SingleThreadedExecutor executor;
  executor.add_node(node->get_node_base_interface());
  // Spinning the executor in collect_parameters also serves the target's parameter services.
  executor.add_node(target->get_node_base_interface());

  const auto [descriptors, values] =
    nodl_observe::collect_parameters(*node, executor, target->get_fully_qualified_name(), 5s);

  ASSERT_EQ(descriptors.size(), values.size());
  std::map<std::string, std::pair<rcl_interfaces::msg::ParameterDescriptor, rcl_interfaces::msg::ParameterValue>>
    by_name;
  for (size_t i = 0; i < descriptors.size(); ++i) {
    by_name[descriptors[i].name] = {descriptors[i], values[i]};
  }

  ASSERT_EQ(by_name.count("gain"), 1u);
  EXPECT_EQ(by_name["gain"].second.type, ParameterType::PARAMETER_DOUBLE);
  EXPECT_DOUBLE_EQ(by_name["gain"].second.double_value, 1.5);
  ASSERT_EQ(by_name.count("frame_id"), 1u);
  EXPECT_EQ(by_name["frame_id"].second.string_value, "base_link");
  // The unset parameter is reported with its declared type and no value.
  ASSERT_EQ(by_name.count("unset"), 1u);
  EXPECT_EQ(by_name["unset"].first.type, ParameterType::PARAMETER_STRING);
  EXPECT_EQ(by_name["unset"].second.type, ParameterType::PARAMETER_NOT_SET);

  executor.remove_node(target->get_node_base_interface());
  executor.remove_node(node->get_node_base_interface());
}

int main(int argc, char ** argv)
{
  ::testing::InitGoogleTest(&argc, argv);
  rclcpp::init(argc, argv);
  const int rc = RUN_ALL_TESTS();
  rclcpp::shutdown();
  return rc;
}
