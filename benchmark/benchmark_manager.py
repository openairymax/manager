#!/usr/bin/env python3
"""
AgentRT Manager 模块性能基准测试

本脚本用于测试 Manager 模块的性能指标，包括：
- 任务管理器吞吐量
- 会话管理器响应时间
- 记忆管理器读写速度
- 技能管理器加载时间

使用方法:
    python benchmark_manager.py --verbose
    python benchmark_manager.py --iterations 1000
    python benchmark_manager.py --output report.json
"""

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

# 尝试导入必要的模块，如果不存在则使用 mock
try:
    from agentrt.modules.task.manager import TaskManager
    from agentrt.modules.session.manager import SessionManager
    from agentrt.modules.memory.manager import MemoryManager
    from agentrt.modules.skill.manager import SkillManager
    MODULES_AVAILABLE = True
except ImportError:
    MODULES_AVAILABLE = False


@dataclass
class BenchmarkResult:
    """基准测试结果"""
    name: str
    iterations: int
    total_time_ms: float
    avg_time_ms: float
    min_time_ms: float
    max_time_ms: float
    ops_per_second: float
    std_dev_ms: Optional[float] = None
    # O-40：以真实执行结果判定成功与否，失败不再伪造为成功
    success: bool = True
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "iterations": self.iterations,
            "total_time_ms": self.total_time_ms,
            "avg_time_ms": self.avg_time_ms,
            "min_time_ms": self.min_time_ms,
            "max_time_ms": self.max_time_ms,
            "ops_per_second": self.ops_per_second,
            "std_dev_ms": self.std_dev_ms,
            "success": self.success,
            "error": self.error,
        }


class PerformanceBenchmark:
    """性能基准测试类"""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.results: List[BenchmarkResult] = []
        self.start_time = time.time()

    def log(self, message: str) -> None:
        """打印日志消息"""
        if self.verbose:
            print(f"  [Benchmark] {message}")

    def measure(
        self,
        name: str,
        func: Callable[[], Any],
        iterations: int = 100,
        warmup: int = 10
    ) -> BenchmarkResult:
        """测量函数执行性能

        Args:
            name: 测试名称
            func: 要测量的函数
            iterations: 迭代次数
            warmup: 预热次数

        Returns:
            BenchmarkResult: 测试结果
        """
        self.log(f"开始测量: {name}")

        errors: List[str] = []

        # 预热（失败则如实记录，不再静默忽略）
        self.log(f"预热 {warmup} 次...")
        for _ in range(warmup):
            try:
                func()
            except Exception as exc:  # noqa: BLE001 - 需如实记录真实失败
                errors.append(f"预热失败: {exc}")
                break

        # 实际测量：逐次执行并记录真实异常，success 由实际结果判定
        self.log(f"执行 {iterations} 次测量...")
        times_ms: List[float] = []
        if not errors:
            for _ in range(iterations):
                start = time.perf_counter()
                try:
                    func()
                except Exception as exc:  # noqa: BLE001
                    if len(errors) < 1:
                        errors.append(f"执行失败: {exc}")
                    continue
                end = time.perf_counter()
                times_ms.append((end - start) * 1000)

        success = not errors
        actual_iterations = len(times_ms)
        if times_ms:
            total_time = sum(times_ms)
            avg_time = total_time / actual_iterations
            min_time = min(times_ms)
            max_time = max(times_ms)
            ops_per_second = 1000 / avg_time if avg_time > 0 else 0
            variance = sum((t - avg_time) ** 2 for t in times_ms) / actual_iterations
            std_dev = variance ** 0.5
        else:
            total_time = avg_time = min_time = max_time = 0.0
            ops_per_second = std_dev = 0.0

        result = BenchmarkResult(
            name=name,
            iterations=iterations,
            total_time_ms=total_time,
            avg_time_ms=avg_time,
            min_time_ms=min_time,
            max_time_ms=max_time,
            ops_per_second=ops_per_second,
            std_dev_ms=std_dev,
            success=success,
            error=errors[0] if errors else None,
        )

        self.results.append(result)
        if success:
            self.log(f"完成: 平均 {avg_time:.4f}ms, {ops_per_second:.2f} ops/s")
        else:
            self.log(f"失败: {result.error}")

        return result

    def record_failure(self, name: str, error: Exception) -> None:
        """记录一个在测量开始前就失败的基准项（如服务不可达）。"""
        self.results.append(
            BenchmarkResult(
                name=name,
                iterations=0,
                total_time_ms=0.0,
                avg_time_ms=0.0,
                min_time_ms=0.0,
                max_time_ms=0.0,
                ops_per_second=0.0,
                std_dev_ms=0.0,
                success=False,
                error=str(error),
            )
        )
        self.log(f"失败: {name}: {error}")

    def print_summary(self) -> None:
        """打印测试摘要"""
        elapsed = time.time() - self.start_time
        print("\n" + "=" * 70)
        print("AgentRT Manager 模块性能基准测试报告")
        print("=" * 70)
        print(f"测试时间: {datetime.now().isoformat()}")
        print(f"总耗时: {elapsed:.2f}秒")
        print(f"测试项目: {len(self.results)}")
        print("-" * 70)
        print(f"{'测试名称':<30} {'平均耗时':<12} {'吞吐量':<15} {'标准差':<10}")
        print("-" * 70)

        for r in self.results:
            print(
                f"{r.name:<30} "
                f"{r.avg_time_ms:>8.4f}ms  "
                f"{r.ops_per_second:>10.2f} ops/s  "
                f"{r.std_dev_ms:>8.4f}ms"
            )

        print("-" * 70)
        print("\n性能评级:")

        for r in self.results:
            if not r.success:
                print(f"  {r.name}: 失败 ({r.error})")
                continue
            if r.avg_time_ms < 1.0:
                rating = "🟢 优秀"
            elif r.avg_time_ms < 10.0:
                rating = "🟡 良好"
            elif r.avg_time_ms < 100.0:
                rating = "🟠 一般"
            else:
                rating = "🔴 需优化"

            print(f"  {r.name}: {rating} (平均 {r.avg_time_ms:.4f}ms)")

        print("=" * 70)

    def save_results(self, filepath: str) -> None:
        """保存结果到JSON文件"""
        output = {
            "timestamp": datetime.now().isoformat(),
            "total_elapsed_seconds": time.time() - self.start_time,
            "results": [r.to_dict() for r in self.results]
        }

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)

        print(f"\n结果已保存到: {filepath}")


def create_api_client(endpoint: Optional[str] = None):
    """创建真实 APIClient（AgentRT SDK）。

    O-40：基准测试不再使用恒返回成功的 Mock；必须对真实服务执行请求。
    SDK 不可用或端点非法时显式抛错，由调用方如实记录失败。
    """
    from agentrt.client import Client, ClientConfig

    config = ClientConfig()
    if endpoint:
        config.endpoint = endpoint
    config.validate()
    return Client(config)


def benchmark_task_manager(
    benchmark: PerformanceBenchmark, iterations: int, endpoint: Optional[str] = None
) -> None:
    """测试任务管理器性能"""
    from agentrt.modules.task.manager import TaskManager

    api = create_api_client(endpoint)
    manager = TaskManager(api)

    # 测试任务提交
    benchmark.measure(
        "TaskManager.submit",
        lambda: manager.submit(f"task_{time.time()}"),
        iterations=iterations
    )

    # 测试任务查询
    benchmark.measure(
        "TaskManager.query",
        lambda: manager.query("task_1"),
        iterations=iterations
    )

    # 测试任务列表
    benchmark.measure(
        "TaskManager.list",
        lambda: manager.list(),
        iterations=iterations
    )


def benchmark_session_manager(
    benchmark: PerformanceBenchmark, iterations: int, endpoint: Optional[str] = None
) -> None:
    """测试会话管理器性能"""
    from agentrt.modules.session.manager import SessionManager

    api = create_api_client(endpoint)
    manager = SessionManager(api)

    # 测试会话创建
    benchmark.measure(
        "SessionManager.create",
        lambda: manager.create("user_test"),
        iterations=iterations
    )

    # 测试会话获取
    benchmark.measure(
        "SessionManager.get",
        lambda: manager.get("sess_1"),
        iterations=iterations
    )

    # 测试会话关闭
    benchmark.measure(
        "SessionManager.close",
        lambda: manager.close("sess_1"),
        iterations=iterations
    )


def benchmark_memory_manager(
    benchmark: PerformanceBenchmark, iterations: int, endpoint: Optional[str] = None
) -> None:
    """测试记忆管理器性能"""
    from agentrt.modules.memory.manager import MemoryManager
    from agentrt.types.common import MemoryLayer

    api = create_api_client(endpoint)
    manager = MemoryManager(api)

    # 测试记忆写入
    benchmark.measure(
        "MemoryManager.write",
        lambda: manager.write(f"memory_content_{time.time()}", MemoryLayer.L1),
        iterations=iterations
    )

    # 测试记忆搜索
    benchmark.measure(
        "MemoryManager.search",
        lambda: manager.search("test query"),
        iterations=iterations
    )

    # 测试记忆列表
    benchmark.measure(
        "MemoryManager.list",
        lambda: manager.list(),
        iterations=iterations
    )


def benchmark_skill_manager(
    benchmark: PerformanceBenchmark, iterations: int, endpoint: Optional[str] = None
) -> None:
    """测试技能管理器性能"""
    from agentrt.modules.skill.manager import SkillManager

    api = create_api_client(endpoint)
    manager = SkillManager(api)

    # 测试技能加载
    benchmark.measure(
        "SkillManager.load",
        lambda: manager.load("skill_1"),
        iterations=iterations
    )

    # 测试技能列表
    benchmark.measure(
        "SkillManager.list",
        lambda: manager.list(),
        iterations=iterations
    )

    # 测试技能获取
    benchmark.measure(
        "SkillManager.get",
        lambda: manager.get("skill_1"),
        iterations=iterations
    )


def main():
    parser = argparse.ArgumentParser(
        description="AgentRT Manager 模块性能基准测试"
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="显示详细日志"
    )
    parser.add_argument(
        "-i", "--iterations",
        type=int,
        default=100,
        help="每个测试的迭代次数 (默认: 100)"
    )
    parser.add_argument(
        "-o", "--output",
        type=str,
        default=None,
        help="输出JSON结果文件路径"
    )
    parser.add_argument(
        "--endpoint",
        type=str,
        default=None,
        help="AgentRT 服务端点（默认读 AGENTRT_ENDPOINT）"
    )
    parser.add_argument(
        "--skip-modules",
        action="store_true",
        help="跳过实际模块测试 (仅测试框架)"
    )

    args = parser.parse_args()

    print("=" * 70)
    print("AgentRT Manager 模块性能基准测试")
    print("=" * 70)
    print(f"迭代次数: {args.iterations}")
    print(f"详细模式: {'是' if args.verbose else '否'}")
    print("-" * 70)

    benchmark = PerformanceBenchmark(verbose=args.verbose)

    if not args.skip_modules and MODULES_AVAILABLE:
        print("\n开始性能测试...")
        print("-" * 70)

        try:
            benchmark_task_manager(benchmark, args.iterations, args.endpoint)
        except Exception as e:
            benchmark.record_failure("TaskManager", e)

        try:
            benchmark_session_manager(benchmark, args.iterations, args.endpoint)
        except Exception as e:
            benchmark.record_failure("SessionManager", e)

        try:
            benchmark_memory_manager(benchmark, args.iterations, args.endpoint)
        except Exception as e:
            benchmark.record_failure("MemoryManager", e)

        try:
            benchmark_skill_manager(benchmark, args.iterations, args.endpoint)
        except Exception as e:
            benchmark.record_failure("SkillManager", e)

    else:
        # 仅测试框架
        print("\n执行框架测试...")
        print("-" * 70)

        def dummy_operation():
            """模拟耗时操作"""
            _ = sum(range(100))

        benchmark.measure(
            "Framework.dummy_operation",
            dummy_operation,
            iterations=args.iterations
        )

    # 打印摘要
    benchmark.print_summary()

    # 保存结果
    if args.output:
        benchmark.save_results(args.output)

    return 0


if __name__ == "__main__":
    sys.exit(main())
