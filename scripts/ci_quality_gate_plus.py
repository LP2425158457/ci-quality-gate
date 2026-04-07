#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ci_quality_gate_plus.py - 增强版 CI/CD 质量门禁脚本

支持 8 项校验规则，涵盖代码审核、安全漏洞、覆盖率、构建性能等多个维度。

使用方式:
    python ci_quality_gate_plus.py --report_path ./reports/quality_report.json

依赖:
    pip install requests jira
"""

import argparse
import json
import sys
import csv
import os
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


# ══════════════════════════════════════════════════════════════
# 规则定义
# ══════════════════════════════════════════════════════════════

RULES = {
    "G-01": {
        "name": "代码审核通过率",
        "field": "pass_rate",
        "threshold": 0.95,
        "compare": "ge",
        "level": "block",
        "message": "通过率 {value:.1%} < 95%，阻断构建"
    },
    "G-02": {
        "name": "致命缺陷数",
        "field": "fatal_issues",
        "threshold": 0,
        "compare": "eq",
        "level": "block",
        "message": "存在 {value} 个致命缺陷（F/C/High），阻断构建"
    },
    "G-03": {
        "name": "单元测试覆盖率",
        "field": "coverage_rate",
        "threshold": 0.80,
        "compare": "ge",
        "level": "warn",
        "message": "覆盖率 {value:.1%} < 80%，建议提升覆盖率"
    },
    "G-04-Critical": {
        "name": "安全漏洞-Critical",
        "field": "security_issues.Critical",
        "threshold": 0,
        "compare": "eq",
        "level": "block",
        "message": "存在 {value} 个 Critical 安全漏洞，阻断构建"
    },
    "G-04-High": {
        "name": "安全漏洞-High",
        "field": "security_issues.High",
        "threshold": 0,
        "compare": "eq",
        "level": "block",
        "message": "存在 {value} 个 High 安全漏洞，阻断构建"
    },
    "G-05": {
        "name": "构建时长",
        "field": "build_duration_seconds",
        "threshold": 600,
        "compare": "le",
        "level": "warn",
        "message": "构建时长 {value}s > 600s(10min)，建议优化"
    },
    "G-06-Blocker": {
        "name": "SonarQube Blocker 问题",
        "field": "sonar_issues.BLOCKER",
        "threshold": 0,
        "compare": "eq",
        "level": "block",
        "message": "存在 {value} 个 SonarQube Blocker 问题，阻断构建"
    },
    "G-06-Critical": {
        "name": "SonarQube Critical 问题",
        "field": "sonar_issues.CRITICAL",
        "threshold": 0,
        "compare": "eq",
        "level": "block",
        "message": "存在 {value} 个 SonarQube Critical 问题，阻断构建"
    },
    "G-07": {
        "name": "代码重复率",
        "field": "duplication_rate",
        "threshold": 0.05,
        "compare": "le",
        "level": "warn",
        "message": "代码重复率 {value:.1%} > 5%，建议重构"
    },
    "G-08": {
        "name": "报告非空",
        "field": "total",
        "threshold": 0,
        "compare": "gt",
        "level": "block",
        "message": "代码审核报告为空，无法判断质量"
    }
}


# ══════════════════════════════════════════════════════════════
# 报告加载
# ══════════════════════════════════════════════════════════════

def load_report(report_path: str) -> dict:
    """加载质量报告，支持 JSON 和 CSV 格式。"""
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


# ══════════════════════════════════════════════════════════════
# 质量门禁检查
# ══════════════════════════════════════════════════════════════

def get_field_value(report: dict, field_path: str):
    """获取嵌套字段值，如 'security_issues.Critical'"""
    value = report
    for part in field_path.split("."):
        if isinstance(value, dict):
            value = value.get(part, None)
        else:
            return None
    return value


def compare(value, threshold, compare_type: str) -> bool:
    """执行比较运算。"""
    if value is None:
        return False
    if compare_type == "ge": return value >= threshold
    if compare_type == "le": return value <= threshold
    if compare_type == "eq": return value == threshold
    if compare_type == "gt": return value > threshold
    if compare_type == "lt": return value < threshold
    return False


def check_all_rules(report: dict) -> dict:
    """执行全部规则检查。"""
    results = {
        "passed": [],
        "warnings": [],
        "blocked": [],
        "approved": True,
        "rule_results": {}
    }

    for rule_id, rule in RULES.items():
        field = rule["field"]
        value = get_field_value(report, field)

        if value is None:
            if rule["level"] == "block":
                results["blocked"].append(f"{rule_id} {rule['name']}: 字段 '{field}' 不存在或为空")
                results["approved"] = False
                results["rule_results"][rule_id] = {
                    "status": "missing",
                    "value": None,
                    "rule": rule
                }
            else:
                results["rule_results"][rule_id] = {
                    "status": "skipped",
                    "value": None,
                    "rule": rule
                }
            continue

        ok = compare(value, rule["threshold"], rule["compare"])
        msg = rule["message"].replace("{value:.1%}", f"{value:.1%}").replace("{value}", str(value))

        if rule["level"] == "block":
            if not ok:
                results["blocked"].append(msg)
                results["approved"] = False
                results["rule_results"][rule_id] = {"status": "blocked", "value": value, "rule": rule}
            else:
                results["passed"].append(f"{rule_id} {rule['name']}: {value}")
                results["rule_results"][rule_id] = {"status": "passed", "value": value, "rule": rule}
        else:
            if not ok:
                results["warnings"].append(msg)
                results["rule_results"][rule_id] = {"status": "warning", "value": value, "rule": rule}
            else:
                results["passed"].append(f"{rule_id} {rule['name']}: {value}")
                results["rule_results"][rule_id] = {"status": "passed", "value": value, "rule": rule}

    return results


# ══════════════════════════════════════════════════════════════
# 飞书通知
# ══════════════════════════════════════════════════════════════

def send_feishu_notification(webhook_url: str, result: dict, report: dict) -> bool:
    """发送飞书机器人通知。"""
    if not requests or not webhook_url:
        return False

    color = "red" if result["blocked"] else "green"
    title = "🚨 CI/CD 质量门禁拒绝" if result["blocked"] else "✅ CI/CD 质量门禁通过"

    blocks = []

    # 通过/拒绝概览
    status_text = f"**门禁结果：** {'❌ 拒绝' if result['blocked'] else '✅ 通过'}\n"
    status_text += f"**通过规则：** {len(result['passed'])} 项\n"
    if result['warnings']:
        status_text += f"**警告规则：** {len(result['warnings'])} 项\n"
    if result['blocked']:
        status_text += f"**阻断规则：** {len(result['blocked'])} 项"

    blocks.append({
        "tag": "div",
        "text": {"tag": "lark_md", "content": status_text}
    })

    blocks.append({"tag": "hr"})

    # 阻断详情
    if result["blocked"]:
        blocks.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": "**🚫 阻断原因：**"}
        })
        for b in result["blocked"]:
            blocks.append({
                "tag": "div",
                "text": {"tag": "lark_md", "content": f"• {b}"}
            })

    # 警告详情
    if result["warnings"]:
        blocks.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": "**⚠️ 警告（不阻断）：**"}
        })
        for w in result["warnings"]:
            blocks.append({
                "tag": "div",
                "text": {"tag": "lark_md", "content": f"• {w}"}
            })

    # 关键指标
    pass_rate = report.get("pass_rate", 0)
    coverage = report.get("coverage_rate", "N/A")
    build_time = report.get("build_duration_seconds", "N/A")
    if isinstance(build_time, (int, float)):
        build_time = f"{build_time}s"

    blocks.append({"tag": "hr"})
    blocks.append({
        "tag": "div",
        "text": {
            "tag": "lark_md",
            "content": (
                f"**关键指标：**\n"
                f"• 审核通过率：{pass_rate:.1%}（阈值 95%）\n"
                f"• 测试覆盖率：{coverage if coverage == 'N/A' else f'{coverage:.1%}'}\n"
                f"• 构建时长：{build_time}（阈值 10min）\n"
                f"• 致命缺陷：{report.get('fatal_issues', 0)}"
            )
        }
    })

    blocks.append({"tag": "hr"})
    blocks.append({
        "tag": "note",
        "elements": [{"tag": "plain_text", "content": f"ci-quality-gate-plus | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"}]
    })

    payload = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": title},
                "template": color,
            },
            "elements": blocks
        }
    }

    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        return resp.status_code == 200
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════
# Jira 更新
# ══════════════════════════════════════════════════════════════

def get_jira_client():
    if JIRA is None:
        raise ImportError("jira 库未安装: pip install jira")

    url = os.environ.get("JIRA_URL", "http://jira.kingdee.com:6888/")
    user = os.environ.get("JIRA_USER", "")
    token = os.environ.get("JIRA_TOKEN", "")

    if not all([user, token]):
        raise ValueError("缺少环境变量: JIRA_USER, JIRA_TOKEN")

    return JIRA(server=url, basic_auth=(user, token))


def update_jira_issue(result: dict, report: dict, issue_key: str = None,
                      transition_pass: str = None, transition_fail: str = None) -> bool:
    """更新 Jira Issue 状态和评论。"""
    if not issue_key:
        issue_key = os.environ.get("JIRA_ISSUE", "").strip()

    if not issue_key:
        return False

    try:
        jira = get_jira_client()
        issue = jira.issue(issue_key)

        # 构建评论
        lines = [f"*CI/CD 质量门禁报告* （{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}）"]
        lines.append(f"*结果：* {'✅ 通过' if result['approved'] else '❌ 拒绝'}")
        lines.append(f"*通过规则：* {len(result['passed'])} 项")
        if result['warnings']:
            lines.append(f"*警告规则：* {len(result['warnings'])} 项")
        if result['blocked']:
            lines.append(f"*阻断规则：* {len(result['blocked'])} 项")

        if result['blocked']:
            lines.append(f"\n*🚫 阻断原因：*")
            for b in result['blocked']:
                lines.append(f"  • {b}")

        if result['warnings']:
            lines.append(f"\n*⚠️ 警告：*")
            for w in result['warnings']:
                lines.append(f"  • {w}")

        lines.append(f"\n*关键指标：*")
        lines.append(f"  • 审核通过率：{report.get('pass_rate', 0):.1%}")
        lines.append(f"  • 测试覆盖率：{report.get('coverage_rate', 'N/A')}")
        lines.append(f"  • 构建时长：{report.get('build_duration_seconds', 'N/A')}s")
        lines.append(f"  • 致命缺陷：{report.get('fatal_issues', 0)}")

        jira.add_comment(issue, "\n".join(lines))

        # 状态流转
        t_name = transition_pass if result['approved'] else transition_fail
        if t_name:
            transitions = {t.name: t.id for t in jira.transitions(issue)}
            if t_name in transitions:
                jira.transition_issue(issue, transitions[t_name])
                return True

        return True

    except Exception as e:
        print(f"Jira 更新失败: {e}")
        return False


# ══════════════════════════════════════════════════════════════
# 主入口
# ══════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="增强版 CI/CD 质量门禁")
    parser.add_argument("--report_path", required=True, help="质量报告路径（JSON/CSV）")
    parser.add_argument("--threshold", type=float, default=0.95, help="通过率阈值（兼容旧参数）")
    parser.add_argument("--feishu_webhook", default=os.environ.get("FEISHU_WEBHOOK", ""), help="飞书 Webhook")
    parser.add_argument("--jira_issue", default=os.environ.get("JIRA_ISSUE", ""), help="Jira Issue Key")
    parser.add_argument("--transition_on_pass", default=os.environ.get("JIRA_TRANSITION_PASS", ""), help="通过时状态")
    parser.add_argument("--transition_on_fail", default=os.environ.get("JIRA_TRANSITION_FAIL", ""), help="拒绝时状态")
    parser.add_argument("--mode", choices=["text", "json"], default="text", help="输出格式")
    parser.add_argument("--allow_warn", action="store_true", help="允许警告规则存在（即通过但不推荐）")

    args = parser.parse_args()

    # 1. 加载报告
    try:
        report = load_report(args.report_path)
    except Exception as e:
        result = {"approved": False, "blocked": True, "message": f"加载报告失败: {e}"}
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.mode == "json" else f"❌ {e}")
        sys.exit(1)

    # 2. 自动计算 pass_rate（如果报告未提供）
    if "pass_rate" not in report and "total" in report and "passed" in report:
        report["pass_rate"] = report["passed"] / report["total"] if report["total"] > 0 else 0

    # 3. 执行规则检查
    result = check_all_rules(report)

    # 4. 允许警告但仍通过
    if args.allow_warn and not result["blocked"]:
        result["approved"] = True

    # 5. 输出结果
    if args.mode == "json":
        output = {
            "approved": result["approved"],
            "blocked": bool(result["blocked"]),
            "passed_rules": result["passed"],
            "warning_rules": result["warnings"],
            "blocked_rules": result["blocked"],
            "rule_results": {
                k: {"status": v["status"], "value": v["value"]}
                for k, v in result["rule_results"].items()
            },
            "message": "✅ 门禁通过" if result["approved"] else "❌ 门禁拒绝"
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print("=" * 60)
        print(f"CI/CD 质量门禁检查结果")
        print("=" * 60)
        print(f"\n✅ 通过规则（{len(result['passed'])} 项）：")
        for p in result["passed"]:
            print(f"   ✅ {p}")

        if result["warnings"]:
            print(f"\n⚠️  警告规则（{len(result['warnings'])} 项）：")
            for w in result["warnings"]:
                print(f"   ⚠️  {w}")

        if result["blocked"]:
            print(f"\n🚫 阻断规则（{len(result['blocked'])} 项）：")
            for b in result["blocked"]:
                print(f"   ❌ {b}")

        print()
        if result["approved"]:
            print(f"✅ 门禁通过（允许警告存在={args.allow_warn}）")
        else:
            print(f"❌ 门禁拒绝")
        print()

    # 6. Jira 更新
    if args.jira_issue:
        update_jira_issue(
            result, report,
            args.jira_issue,
            args.transition_on_pass,
            args.transition_on_fail
        )

    # 7. 飞书通知（拒绝时必须通知）
    if result["blocked"] and args.feishu_webhook:
        send_feishu_notification(args.feishu_webhook, result, report)

    sys.exit(0 if result["approved"] else 1)


if __name__ == "__main__":
    main()
