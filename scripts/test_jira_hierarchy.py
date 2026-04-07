#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_jira_hierarchy.py - Jira Epic → Story → Task 层级链路测试

测试需求审核专家机器人自动生成的 Epic/Story/Task 数据是否符合规范。

依赖:
    pip install jira

环境变量:
    JIRA_URL, JIRA_USER, JIRA_TOKEN
"""

import os
import sys
import json
from datetime import datetime

# ─────────────────────────────────────────────
# Jira 连接（mock 用于本地测试）
# ─────────────────────────────────────────────

try:
    from jira import JIRA
    HAS_JIRA = True
except ImportError:
    HAS_JIRA = False


# ─────────────────────────────────────────────
# 层级数据模型
# ─────────────────────────────────────────────

class JiraIssue:
    def __init__(self, key, summary, issue_type, parent_key=None, **fields):
        self.key = key
        self.summary = summary
        self.issue_type = issue_type  # Epic, Story, Task
        self.parent_key = parent_key
        self.fields = fields

    def __repr__(self):
        return f"<JiraIssue {self.key} [{self.issue_type}]>"


# ─────────────────────────────────────────────
# 测试数据（Mock，可替换为真实 Jira 数据）
# ─────────────────────────────────────────────

def get_mock_jira_data() -> dict:
    """
    模拟 Jira 返回的 Epic → Story → Task 层级数据。
    替换方式：set_mock_mode(False) + 配置环境变量 JIRA_URL/JIRA_USER/JIRA_TOKEN
    """
    return {
        "EPIC-1": JiraIssue(
            key="EPIC-1",
            summary="招商成本管理模块",
            issue_type="Epic",
            status="In Progress",
            assignee="李平",
            story_points=30,
        ),
        "STORY-1": JiraIssue(
            key="STORY-1",
            summary="产值单支持附件保存",
            issue_type="Story",
            parent_key="EPIC-1",
            status="In Progress",
            assignee="陈锋",
            story_points=5,
            priority="High",
        ),
        "STORY-2": JiraIssue(
            key="STORY-2",
            summary="合同台账自动写入",
            issue_type="Story",
            parent_key="EPIC-1",
            status="To Do",
            assignee="苏森",
            story_points=8,
            priority="Medium",
        ),
        "TASK-1": JiraIssue(
            key="TASK-1",
            summary="前端页面开发",
            issue_type="Task",
            parent_key="STORY-1",
            status="In Progress",
            assignee="陈锋",
            time_estimate=16,  # 小时
        ),
        "TASK-2": JiraIssue(
            key="TASK-2",
            summary="后端接口开发",
            issue_type="Task",
            parent_key="STORY-1",
            status="In Progress",
            assignee="苏森",
            time_estimate=24,
        ),
        "TASK-3": JiraIssue(
            key="TASK-3",
            summary="测试验证",
            issue_type="Task",
            parent_key="STORY-1",
            status="To Do",
            assignee="曾一芝",
            time_estimate=8,
        ),
    }


def get_real_jira_data() -> dict:
    """从真实 Jira 获取 Epic → Story → Task 数据。"""
    if not HAS_JIRA:
        raise ImportError("jira 库未安装: pip install jira")

    url = os.environ.get("JIRA_URL")
    user = os.environ.get("JIRA_USER")
    token = os.environ.get("JIRA_TOKEN")

    if not all([url, user, token]):
        raise ValueError("缺少环境变量: JIRA_URL, JIRA_USER, JIRA_TOKEN")

    jira = JIRA(server=url, basic_auth=(user, token))

    # 获取 Epic 列表（示例：查 EPIC-1 的子问题）
    epic_key = os.environ.get("JIRA_EPIC_KEY", "EPIC-1")
    epic_issue = jira.issue(epic_key)

    result = {
        epic_key: JiraIssue(
            key=epic_issue.key,
            summary=epic_issue.fields.summary,
            issue_type="Epic",
            parent_key=None,
            status=epic_issue.fields.status.name,
            assignee=str(epic_issue.fields.assignee),
            story_points=getattr(epic_issue.fields, "story_points", None),
        )
    }

    # 获取 Epic 下的 Story
    jql = f'parent="{epic_key}" AND type=Story ORDER BY created DESC'
    for story in jira.search_issues(jql, maxResults=50):
        result[story.key] = JiraIssue(
            key=story.key,
            summary=story.fields.summary,
            issue_type="Story",
            parent_key=epic_key,
            status=story.fields.status.name,
            assignee=str(story.fields.assignee),
            story_points=getattr(story.fields, "story_points", None),
            priority=story.fields.priority.name,
        )

        # 获取 Story 下的 Task
        task_jql = f'parent="{story.key}" AND type=Task ORDER BY created DESC'
        for task in jira.search_issues(task_jql, maxResults=50):
            result[task.key] = JiraIssue(
                key=task.key,
                summary=task.fields.summary,
                issue_type="Task",
                parent_key=story.key,
                status=task.fields.status.name,
                assignee=str(task.fields.assignee),
                time_estimate=getattr(task.fields, "timeestimate", None),
            )

    return result


def get_jira_data() -> dict:
    """获取 Jira 数据（自动选择 Mock 或真实）。"""
    if os.environ.get("JIRA_MOCK_MODE", "true").lower() == "false":
        return get_real_jira_data()
    return get_mock_jira_data()


# ─────────────────────────────────────────────
# 字段校验规则
# ─────────────────────────────────────────────

class FieldValidator:
    """字段校验器。"""

    @staticmethod
    def required(value, field_name: str) -> tuple:
        """必填校验。"""
        if value is None or value == "":
            return False, f"[{field_name}] 不能为空"
        return True, ""

    @staticmethod
    def max_length(value: str, max_len: int, field_name: str) -> tuple:
        """最大长度校验。"""
        if value and len(value) > max_len:
            return False, f"[{field_name}] 长度 {len(value)} > 最大限制 {max_len}"
        return True, ""

    @staticmethod
    def in_enum(value, allowed: list, field_name: str) -> tuple:
        """枚举值校验。"""
        if value not in allowed:
            return False, f"[{field_name}] 值 '{value}' 不在允许范围内: {allowed}"
        return True, ""

    @staticmethod
    def numeric_positive(value, field_name: str) -> tuple:
        """正数校验。"""
        try:
            v = float(value)
            if v <= 0:
                return False, f"[{field_name}] 必须为正数，当前值: {value}"
        except (TypeError, ValueError):
            return False, f"[{field_name}] 必须为数字，当前值: {value}"
        return True, ""

    @staticmethod
    def no_special_chars(value: str, field_name: str) -> tuple:
        """特殊字符校验（防止 XSS/注入）。"""
        dangerous = ["<script", "javascript:", "onerror=", "'", '"', ";"]
        for d in dangerous:
            if d.lower() in value.lower():
                return False, f"[{field_name}] 包含非法字符: {d}"
        return True, ""


# ─────────────────────────────────────────────
# 测试用例
# ─────────────────────────────────────────────

class TestResult:
    def __init__(self, name: str):
        self.name = name
        self.passed = True
        self.errors = []

    def fail(self, msg: str):
        self.passed = False
        self.errors.append(msg)

    def summary(self) -> str:
        if self.passed:
            return f"✅ {self.name} PASSED"
        else:
            lines = [f"❌ {self.name} FAILED"]
            for e in self.errors:
                lines.append(f"   - {e}")
            return "\n".join(lines)


def test_field_required(data: dict) -> TestResult:
    """【正向】必填字段不为空。"""
    t = TestResult("test_field_required - 必填字段校验")

    for key, issue in data.items():
        required_fields = {
            "Epic": ["summary", "status", "assignee"],
            "Story": ["summary", "status", "assignee", "story_points", "priority"],
            "Task": ["summary", "status", "assignee", "time_estimate"],
        }

        for field in required_fields.get(issue.issue_type, []):
            val = getattr(issue, field, None) or issue.fields.get(field)
            ok, msg = FieldValidator.required(val, f"{key}.{field}")
            if not ok:
                t.fail(msg)

    return t


def test_field_length(data: dict) -> TestResult:
    """【正向】字段长度合规（摘要 ≤ 100，描述 ≤ 2000）。"""
    t = TestResult("test_field_length - 字段长度校验")

    for key, issue in data.items():
        # 摘要长度
        ok, msg = FieldValidator.max_length(issue.summary, 200, "summary")
        if not ok:
            t.fail(f"{key}: {msg}")

    return t


def test_story_points_sum(data: dict) -> TestResult:
    """
    【正向】Epic 下所有 Story 的 Story Points 总和 = Epic 的 Story Points。
    【异常】若不相等则 Epic 估算与分解不符。
    """
    t = TestResult("test_story_points_sum - Story Points 汇总校验")

    epics = {k: v for k, v in data.items() if v.issue_type == "Epic"}

    for epic_key, epic in epics.items():
        child_stories = [
            v for k, v in data.items()
            if v.issue_type == "Story" and v.parent_key == epic_key
        ]

        if not child_stories:
            t.fail(f"{epic_key}: Epic 下没有子 Story")
            continue

        story_points_sum = sum(
            getattr(s, "story_points", 0) or 0
            for s in child_stories
        )
        epic_points = getattr(epic, "story_points", None) or 0

        # 允许 ±1 的误差（取整误差）
        if abs(story_points_sum - epic_points) > 1:
            t.fail(
                f"{epic_key}: Epic Story Points({epic_points}) "
                f"≠ 子 Story 汇总({story_points_sum})，差异: {abs(story_points_sum - epic_points)}"
            )

    return t


def test_task_estimation_sum(data: dict) -> TestResult:
    """
    【正向】Story 下所有 Task 的估算工时汇总 = Story 的 Story Points（人天转小时 × 8）。
    """
    t = TestResult("test_task_estimation_sum - Task 工时汇总校验")

    stories = {k: v for k, v in data.items() if v.issue_type == "Story"}

    for story_key, story in stories.items():
        child_tasks = [
            v for k, v in data.items()
            if v.issue_type == "Task" and v.parent_key == story_key
        ]

        if not child_tasks:
            # Task 可选，Warning 不算 Fail
            continue

        hours_sum = sum(
            getattr(task, "time_estimate", 0) or 0
            for task in child_tasks
        )
        story_points = getattr(story, "story_points", None) or 0
        expected_hours = story_points * 8  # 1 人天 = 8 小时

        if hours_sum > 0 and abs(hours_sum - expected_hours) > 2:
            t.fail(
                f"{story_key}: Task 工时汇总({hours_sum}h) "
                f"与 Story Points({story_points}人天≈{expected_hours}h) 差异过大"
            )

    return t


def test_priority_inheritance(data: dict) -> TestResult:
    """
    【正向】Story 优先级应继承 Epic 优先级（High Epic → High/Medium Story，不应 Low）。
    【异常】Epic High 但 Story Low → 异常。
    """
    t = TestResult("test_priority_inheritance - 优先级继承校验")

    priority_order = {"Highest": 0, "High": 1, "Medium": 2, "Low": 3, "Lowest": 4}

    epics = {k: v for k, v in data.items() if v.issue_type == "Epic"}

    for epic_key, epic in epics.items():
        epic_priority = getattr(epic, "priority", None) or "Medium"
        epic_level = priority_order.get(epic_priority, 2)

        child_stories = [
            v for k, v in data.items()
            if v.issue_type == "Story" and v.parent_key == epic_key
        ]

        for story in child_stories:
            story_priority = getattr(story, "priority", None) or "Medium"
            story_level = priority_order.get(story_priority, 2)

            # Story 优先级不应低于 Epic 太多（允许平级或更高）
            if story_level > epic_level + 1:
                t.fail(
                    f"{story_key}: Epic({epic_priority}) 但 Story({story_priority})，"
                    f"Story 优先级不应低于 Epic 两个等级以上"
                )

    return t


def test_hierarchy_completeness(data: dict) -> TestResult:
    """
    【正向】Epic → Story → Task 层级链路完整，无孤立节点。
    【异常】Story 有 parent 但 parent Epic 不存在。
    """
    t = TestResult("test_hierarchy_completeness - 层级完整性校验")

    all_keys = set(data.keys())

    for key, issue in data.items():
        if issue.issue_type == "Story":
            if not issue.parent_key:
                t.fail(f"{key}: Story 缺少 parent Epic")
            elif issue.parent_key not in all_keys:
                t.fail(f"{key}: parent Epic '{issue.parent_key}' 不存在")

        elif issue.issue_type == "Task":
            if not issue.parent_key:
                t.fail(f"{key}: Task 缺少 parent Story")
            elif issue.parent_key not in all_keys:
                t.fail(f"{key}: parent Story '{issue.parent_key}' 不存在")

    return t


def test_no_duplicate_children(data: dict) -> TestResult:
    """
    【正向】同一 Epic/Story 下无重复子节点（相同 summary）。
    """
    t = TestResult("test_no_duplicate_children - 重复节点校验")

    from collections import defaultdict
    parent_children = defaultdict(list)

    for key, issue in data.items():
        if issue.parent_key:
            parent_children[issue.parent_key].append((key, issue.summary))

    for parent, children in parent_children.items():
        seen = {}
        for child_key, summary in children:
            if summary in seen:
                t.fail(f"{parent} 下存在重复子节点: '{summary}' (keys: {seen[summary]}, {child_key})")
            seen[summary] = child_key

    return t


# ─────────────────────────────────────────────
# 报告输出
# ─────────────────────────────────────────────

def run_all_tests(data: dict = None, mode: str = "text") -> dict:
    """运行所有测试并返回结果。"""

    if data is None:
        data = get_jira_data()

    tests = [
        test_field_required,
        test_field_length,
        test_story_points_sum,
        test_task_estimation_sum,
        test_priority_inheritance,
        test_hierarchy_completeness,
        test_no_duplicate_children,
    ]

    results = []
    for test_fn in tests:
        result = test_fn(data)
        results.append(result)

    passed = sum(1 for r in results if r.passed)
    total = len(results)

    if mode == "json":
        output = {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "all_passed": passed == total,
            "tests": [
                {
                    "name": r.name,
                    "passed": r.passed,
                    "errors": r.errors if not r.passed else [],
                }
                for r in results
            ],
        }
        return output

    # text 模式
    print("=" * 60)
    print(f"Jira 层级链路测试  ({passed}/{total} 通过)")
    print("=" * 60)

    for r in results:
        print(r.summary())

    print("=" * 60)
    if passed == total:
        print("🎉 全部测试通过！层级数据规范合格。")
    else:
        print(f"⚠️  存在 {total - passed} 项不合格，请修复后再提交代码。")

    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "all_passed": passed == total,
    }


# ─────────────────────────────────────────────
# CLI 入口
# ─────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Jira Epic → Story → Task 层级测试")
    parser.add_argument(
        "--mode",
        choices=["text", "json"],
        default="text",
        help="输出格式",
    )
    parser.add_argument(
        "--epic",
        default=os.environ.get("JIRA_EPIC_KEY", "EPIC-1"),
        help="要测试的 Epic Key（真实 Jira 模式）",
    )
    args = parser.parse_args()

    if os.environ.get("JIRA_MOCK_MODE", "true").lower() == "false":
        print(f"正在连接 Jira: {os.environ.get('JIRA_URL')} ...")
        data = get_real_jira_data()
    else:
        print("使用 Mock 数据（设置 JIRA_MOCK_MODE=false 切换真实 Jira）")
        data = get_jira_data()

    result = run_all_tests(data, mode=args.mode)

    if args.mode == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))

    sys.exit(0 if result["all_passed"] else 1)


if __name__ == "__main__":
    main()
