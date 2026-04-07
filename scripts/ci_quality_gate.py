#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ci_quality_gate.py - CI/CD 质量门禁脚本

在构建流水线启动前，校验代码审核报告通过率是否达标。
通过后自动更新 Jira Issue 状态，失败时发送飞书通知。

依赖:
    pip install requests jira

Jira 配置（环境变量）:
    JIRA_URL       - Jira 服务器地址，如 https://your-company.atlassian.net
    JIRA_USER      - Jira 用户名/邮箱
    JIRA_TOKEN     - Jira API Token（https://id.atlassian.com/manage-profile/security/api-tokens）
    JIRA_PROJECT   - Jira 项目 KEY，如 "ABC"
"""

import argparse
import json
import os
import sys
import csv
from pathlib import Path
from datetime import datetime

try:
    import requests
except ImportError:
    requests = None

try:
    from jira import JIRA
except ImportError:
    JIRA = None


# ─────────────────────────────────────────────
#  报告加载
# ─────────────────────────────────────────────

def load_report(report_path: str) -> dict:
    """加载代码审核报告，支持 JSON 和 CSV 格式。"""
    path = Path(report_path)
    if not path.exists():
        raise FileNotFoundError(f"报告文件不存在: {report_path}")

    suffix = path.suffix.lower()

    if suffix == ".json":
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    elif suffix in (".csv", ".txt"):
        with open(path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)

        total = len(rows)
        passed = sum(1 for r in rows if r.get("status", "").strip().lower() == "passed")
        failed = total - passed
        fatal_issues = sum(
            1 for r in rows
            if r.get("severity", "").strip().lower() in ("fatal", "critical", "high")
        )

        return {
            "total": total,
            "passed": passed,
            "failed": failed,
            "fatal_issues": fatal_issues,
            "source": "csv",
        }

    else:
        raise ValueError(f"不支持的报告格式: {suffix}，请使用 .json 或 .csv")


# ─────────────────────────────────────────────
#  质量门禁检查
# ─────────────────────────────────────────────

def check_gate(report: dict, threshold: float, fatal_threshold: int) -> dict:
    """执行质量门禁检查。"""
    total = report.get("total", 0)
    passed = report.get("passed", 0)
    fatal_issues = report.get("fatal_issues", 0)

    if total == 0:
        return {
            "approved": False,
            "pass_rate": 0.0,
            "threshold": threshold,
            "total": 0,
            "passed": 0,
            "failed": 0,
            "fatal_issues": 0,
            "message": "代码审核报告为空，无法判断，门禁拒绝",
            "blocked": True,
            "error": True,
        }

    pass_rate = passed / total

    passed_threshold = pass_rate >= threshold
    passed_fatal = fatal_issues <= fatal_threshold
    approved = passed_threshold and passed_fatal

    reasons = []
    if not passed_threshold:
        reasons.append(f"通过率 {pass_rate:.1%} < {threshold:.1%}")
    if not passed_fatal:
        reasons.append(f"致命缺陷数 {fatal_issues} > {fatal_threshold}")

    if approved:
        message = f"✅ 门禁放行  通过率：{pass_rate:.1%} ≥ {threshold:.1%}  致命缺陷：{fatal_issues}"
        blocked = False
    else:
        message = f"❌ 门禁拒绝  {'；'.join(reasons)}，请修复后重试"
        blocked = True

    return {
        "approved": approved,
        "pass_rate": round(pass_rate, 4),
        "threshold": threshold,
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "fatal_issues": fatal_issues,
        "fatal_threshold": fatal_threshold,
        "message": message,
        "blocked": blocked,
        "error": False,
    }


# ─────────────────────────────────────────────
#  飞书通知
# ─────────────────────────────────────────────

def send_feishu_notification(webhook_url: str, result: dict) -> bool:
    """发送飞书机器人通知。"""
    if not requests:
        print("WARNING: requests 库未安装，跳过飞书通知")
        return False

    if not webhook_url:
        return False

    color = "red" if result["blocked"] else "green"
    title = "🚨 CI/CD 构建被质量门禁拒绝" if result["blocked"] else "✅ CI/CD 质量门禁通过"

    payload = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": title},
                "template": color,
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": (
                            f"**通过率：** {result['pass_rate']:.1%} "
                            f"（阈值：{result['threshold']:.1%}）\n"
                            f"**总审核数：** {result['total']}\n"
                            f"**通过：** {result['passed']}  |  "
                            f"**未通过：** {result['failed']}\n"
                            f"**致命缺陷：** {result['fatal_issues']} "
                            f"（阈值：≤{result.get('fatal_threshold', 0)}）"
                        ),
                    },
                },
                {"tag": "hr"},
                {
                    "tag": "note",
                    "elements": [
                        {"tag": "plain_text", "content": "由 ci-quality-gate 自动发送"}
                    ],
                },
            ],
        },
    }

    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        if resp.status_code == 200:
            print(f"飞书通知已发送: {title}")
            return True
        else:
            print(f"飞书通知发送失败: {resp.status_code} {resp.text}")
            return False
    except Exception as e:
        print(f"飞书通知发送异常: {e}")
        return False


# ─────────────────────────────────────────────
#  Jira 更新
# ─────────────────────────────────────────────

def get_jira_client() -> "JIRA":
    """创建 Jira 客户端。"""
    if JIRA is None:
        raise ImportError(
            "jira 库未安装，请运行: pip install jira"
        )

    url = os.environ.get("JIRA_URL")
    user = os.environ.get("JIRA_USER")
    token = os.environ.get("JIRA_TOKEN")

    if not all([url, user, token]):
        raise ValueError(
            "缺少 Jira 环境变量，请设置：\n"
            "  JIRA_URL   - Jira 服务器地址\n"
            "  JIRA_USER  - Jira 用户邮箱\n"
            "  JIRA_TOKEN - Jira API Token\n"
        )

    return JIRA(server=url, basic_auth=(user, token))


def build_jira_comment(result: dict, issue_key: str = None) -> str:
    """构建 Jira 评论内容。"""
    status = "✅ 通过" if result["approved"] else "❌ 拒绝"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    comment = (
        f"*CI/CD 质量门禁报告* （{now}）\n\n"
        f"*门禁结果：* {status}\n"
        f"*通过率：* {result['pass_rate']:.1%} "
        f"（阈值：{result['threshold']:.1%}）\n"
        f"*总审核数：* {result['total']}  "
        f"*通过：* {result['passed']}  "
        f"*未通过：* {result['failed']}\n"
        f"*致命缺陷：* {result['fatal_issues']} "
        f"（阈值：≤{result.get('fatal_threshold', 0)}）\n\n"
        f"{result['message']}"
    )

    if issue_key:
        comment += f"\n\n---\n相关 Issue: {issue_key}"

    return comment


def update_jira_issue(
    result: dict,
    issue_key: str = None,
    transition_on_pass: str = None,
    transition_on_fail: str = None,
) -> bool:
    """
    更新 Jira Issue 状态。

    参数:
        result: 门禁检查结果
        issue_key: Jira Issue Key（如 "ABC-123"），None 时仅更新传入的 issue_key
        transition_on_pass: 通过时对应的 transition name/id
        transition_on_fail: 拒绝时对应的 transition name/id

    Returns:
        是否更新成功
    """
    if not issue_key:
        # 如果没有指定 issue_key，尝试从环境变量 JIRA_ISSUE 获取
        issue_key = os.environ.get("JIRA_ISSUE", "").strip()

    if not issue_key:
        print("未指定 Jira Issue，跳过 Jira 更新")
        return False

    try:
        jira = get_jira_client()
    except (ImportError, ValueError) as e:
        print(f"Jira 连接失败: {e}")
        return False

    try:
        issue = jira.issue(issue_key)

        # 1. 添加评论
        comment = build_jira_comment(result, issue_key)
        jira.add_comment(issue, comment)
        print(f"✅ 已添加 Jira 评论: {issue_key}")

        # 2. 状态流转
        transition_name = (
            transition_on_pass if result["approved"] else transition_on_fail
        )
        if transition_name:
            # 支持 transition name 或 id
            transitions = {t.name: t.id for t in jira.transitions(issue)}
            if transition_name in transitions:
                jira.transition_issue(issue, transitions[transition_name])
                print(f"✅ 已流转 Jira 状态: {issue_key} → {transition_name}")
            else:
                print(f"⚠️ 未找到 Transition: {transition_name}，可用: {list(transitions.keys())}")

        # 3. 更新自定义字段（通过率）
        try:
            # 通用自定义字段（部分 Jira 支持）
            # pass_rate 字段 key 通常为 customfield_xxxx
            pass_rate_field = os.environ.get("JIRA_PASS_RATE_FIELD", "")
            if pass_rate_field:
                issue.update(fields={pass_rate_field: result["pass_rate"]})
                print(f"✅ 已更新通过率字段: {pass_rate_field} = {result['pass_rate']:.1%}")
        except Exception as e:
            print(f"⚠️ 更新自定义字段失败: {e}")

        return True

    except Exception as e:
        print(f"❌ Jira 更新失败: {e}")
        return False


def update_jira_issues_batch(results: list) -> dict:
    """
    批量更新多个 Jira Issue（支持 Epic → Story → Task 链路）。

    results 格式:
        [
            {"issue_key": "ABC-1",   "pass_rate": 0.96, "approved": True,  ...},
            {"issue_key": "ABC-2",   "pass_rate": 0.91, "approved": False, ...},
        ]
    """
    success, failed = [], []

    for item in results:
        ok = update_jira_issue(
            result=item,
            issue_key=item.get("issue_key"),
            transition_on_pass=item.get("transition_on_pass"),
            transition_on_fail=item.get("transition_on_fail"),
        )
        if ok:
            success.append(item.get("issue_key"))
        else:
            failed.append(item.get("issue_key"))

    return {"success": success, "failed": failed}


# ─────────────────────────────────────────────
#  主入口
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="CI/CD 质量门禁 - 校验代码审核报告通过率 + 更新 Jira Issue"
    )
    parser.add_argument(
        "--report_path",
        required=True,
        help="代码审核报告路径（JSON 或 CSV）",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.95,
        help="通过率阈值（0.0~1.0），默认 0.95",
    )
    parser.add_argument(
        "--fatal_threshold",
        type=int,
        default=0,
        help="允许的致命缺陷数上限，默认 0",
    )
    parser.add_argument(
        "--feishu_webhook",
        default=os.environ.get("FEISHU_WEBHOOK", ""),
        help="飞书机器人 Webhook URL（拒绝时通知）",
    )
    parser.add_argument(
        "--jira_issue",
        default=os.environ.get("JIRA_ISSUE", ""),
        help="Jira Issue Key（如 ABC-123），支持环境变量 JIRA_ISSUE",
    )
    parser.add_argument(
        "--transition_on_pass",
        default=os.environ.get("JIRA_TRANSITION_PASS", ""),
        help="通过时流转的 Transition 名称",
    )
    parser.add_argument(
        "--transition_on_fail",
        default=os.environ.get("JIRA_TRANSITION_FAIL", ""),
        help="拒绝时流转的 Transition 名称",
    )
    parser.add_argument(
        "--mode",
        choices=["text", "json"],
        default="text",
        help="输出格式，默认 text",
    )

    args = parser.parse_args()

    # 1. 加载报告
    try:
        report = load_report(args.report_path)
    except Exception as e:
        result = {
            "approved": False,
            "message": f"加载报告失败: {e}",
            "blocked": True,
            "error": True,
        }
        if args.mode == "json":
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"❌ {result['message']}")
        sys.exit(1)

    # 2. 门禁检查
    result = check_gate(report, args.threshold, args.fatal_threshold)

    # 3. 更新 Jira（仅在指定了 issue_key 时）
    jira_updated = False
    if args.jira_issue:
        result_for_jira = dict(result)  # copy
        result_for_jira["issue_key"] = args.jira_issue
        result_for_jira["transition_on_pass"] = args.transition_on_pass
        result_for_jira["transition_on_fail"] = args.transition_on_fail
        jira_updated = update_jira_issue(
            result=result_for_jira,
            issue_key=args.jira_issue,
            transition_on_pass=args.transition_on_pass,
            transition_on_fail=args.transition_on_fail,
        )

    # 4. 拒绝时发送飞书通知
    if result["blocked"] and args.feishu_webhook:
        send_feishu_notification(args.feishu_webhook, result)

    # 5. 输出结果
    if args.mode == "json":
        output = dict(result)
        output["jira_updated"] = jira_updated
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(result["message"])
        print(
            f"   总审核数：{result['total']}   "
            f"通过：{result['passed']}   "
            f"未通过：{result['failed']}   "
            f"致命缺陷：{result['fatal_issues']}"
        )
        if args.jira_issue:
            status = "✅" if jira_updated else "❌"
            print(f"   Jira 更新：{status} {args.jira_issue}")

    # 6. 退出码：0=通过，1=拒绝，2=错误
    if result["error"]:
        sys.exit(2)
    sys.exit(0 if result["approved"] else 1)


if __name__ == "__main__":
    main()
