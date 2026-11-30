// SPDX-FileCopyrightText: 2026 Open Source Robotics Foundation, Inc.
// SPDX-License-Identifier: Apache-2.0
#include <gtest/gtest.h>

#include <atomic>
#include <chrono>
#include <memory>
#include <thread>

#include "rclcpp/rclcpp.hpp"
#include "test_nodl_generators/cpp_params_node_base.hpp"

namespace
{

using std::chrono_literals::operator""ms;

/// Exposes the protected parameter snapshot, and reads the pair of parameters from a reentrant callback group.
class TestNode : public CppParamsNodeBase
{
public:
  TestNode()
  {
    reader_group_ = create_callback_group(rclcpp::CallbackGroupType::Reentrant);
    reader_ = create_wall_timer(
      1ms,
      [this] {
        const auto p = params();
        if (p->pair_a != p->pair_b) {
          ++mixed_reads;
        }
        ++reads;
      },
      reader_group_);
  }

  std::shared_ptr<const cpp_params_node_base::Params> snapshot() const
  {
    return params();
  }

  std::atomic<int> reads{0};
  std::atomic<int> mixed_reads{0};

private:
  rclcpp::CallbackGroup::SharedPtr reader_group_;
  rclcpp::TimerBase::SharedPtr reader_;
};

/// Spins the executor on a thread, and cancels and joins it when it goes out of scope, also after a failed assertion.
class ScopedSpinner
{
public:
  explicit ScopedSpinner(rclcpp::Executor & executor)
  : executor_(executor)
  , thread_([&executor] { executor.spin(); })
  {}

  ~ScopedSpinner()
  {
    stop();
  }

  /// Cancels the executor and joins the thread.
  void stop()
  {
    executor_.cancel();
    if (thread_.joinable()) {
      thread_.join();
    }
  }

private:
  rclcpp::Executor & executor_;
  std::thread thread_;
};

class GeneratedParameters : public ::testing::Test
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

  std::shared_ptr<TestNode> node_ = std::make_shared<TestNode>();
};

TEST_F(GeneratedParameters, SnapshotHoldsTheDefaults)
{
  const auto p = node_->snapshot();

  ASSERT_NE(nullptr, p);
  EXPECT_DOUBLE_EQ(1.5, p->max_speed);
  EXPECT_EQ("bot", p->robot_name);
  EXPECT_TRUE(p->enabled);
}

TEST_F(GeneratedParameters, SetParameterUpdatesTheSnapshotAndKeepsEarlierOnes)
{
  const auto before = node_->snapshot();

  ASSERT_TRUE(node_->set_parameter(rclcpp::Parameter("max_speed", 2.5)).successful);

  EXPECT_DOUBLE_EQ(2.5, node_->snapshot()->max_speed);
  EXPECT_DOUBLE_EQ(1.5, before->max_speed);
}

TEST_F(GeneratedParameters, RejectedUpdateKeepsTheSnapshot)
{
  ASSERT_FALSE(node_->set_parameter(rclcpp::Parameter("max_speed", -1.0)).successful);

  EXPECT_DOUBLE_EQ(1.5, node_->snapshot()->max_speed);
}

TEST_F(GeneratedParameters, ReaderInAnotherCallbackGroupNeverSeesAMixedPair)
{
  rclcpp::executors::MultiThreadedExecutor executor(rclcpp::ExecutorOptions(), 4);
  executor.add_node(node_);
  ScopedSpinner spinner(executor);

  const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(5);
  const auto before_sets = [&] {
    while (0 == node_->reads && std::chrono::steady_clock::now() < deadline) {
      std::this_thread::sleep_for(1ms);
    }
    return node_->reads.load();
  }();
  ASSERT_GT(before_sets, 0);

  // Keep setting until the reader has fired again while the sets were running.
  int sets = 0;
  while ((sets < 300 || node_->reads < before_sets + 20) && std::chrono::steady_clock::now() < deadline) {
    ++sets;
    ASSERT_TRUE(node_->set_parameters_atomically({rclcpp::Parameter("pair_a", sets), rclcpp::Parameter("pair_b", sets)})
                  .successful);
  }
  spinner.stop();

  EXPECT_GE(node_->reads, before_sets + 20);
  EXPECT_EQ(0, node_->mixed_reads);
  EXPECT_EQ(sets, node_->snapshot()->pair_a);
  EXPECT_EQ(sets, node_->snapshot()->pair_b);
}

}  // namespace
