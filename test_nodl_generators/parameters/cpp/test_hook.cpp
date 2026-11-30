// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
#include <gtest/gtest.h>

#include <memory>
#include <stdexcept>
#include <vector>

#include "rclcpp/rclcpp.hpp"
#include "test_nodl_generators/cpp_params_node_base.hpp"

namespace
{

/// Records the speed it is given on each call, and throws on request.
class HookNode : public CppParamsNodeBase
{
public:
  std::vector<double> speeds;
  bool throw_from_hook = false;

  double current_speed() const
  {
    return params()->max_speed;
  }

protected:
  void handle_parameter_update(const cpp_params_node_base::Params & updated) override
  {
    speeds.push_back(updated.max_speed);
    if (throw_from_hook) {
      throw std::runtime_error("hook failed");
    }
  }
};

class ParameterUpdateHook : public ::testing::Test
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

  std::shared_ptr<HookNode> node_ = std::make_shared<HookNode>();
};

TEST_F(ParameterUpdateHook, IsNotCalledForTheInitialValues)
{
  EXPECT_TRUE(node_->speeds.empty());
}

TEST_F(ParameterUpdateHook, IsCalledOncePerSetWithTheNewValue)
{
  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("max_speed", 2.5)).successful);
  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("max_speed", 3.5)).successful);

  EXPECT_EQ((std::vector<double>{2.5, 3.5}), node_->speeds);
}

TEST_F(ParameterUpdateHook, IsCalledForAChangeToAnyParameterOfTheNode)
{
  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("enabled", false)).successful);

  EXPECT_EQ((std::vector<double>{1.5}), node_->speeds);
}

TEST_F(ParameterUpdateHook, IsNotCalledForARejectedValue)
{
  ASSERT_FALSE(node_->set_parameter(rclcpp::Parameter("max_speed", -1.0)).successful);

  EXPECT_TRUE(node_->speeds.empty());
}

TEST_F(ParameterUpdateHook, ExceptionPropagatesOutOfTheSetAfterTheSnapshotIsUpdated)
{
  node_->throw_from_hook = true;

  EXPECT_THROW(node_->set_parameter(rclcpp::Parameter("max_speed", 2.5)), std::runtime_error);

  EXPECT_DOUBLE_EQ(2.5, node_->current_speed());
}

}  // namespace
