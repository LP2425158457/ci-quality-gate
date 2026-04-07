#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ci_quality_gate 单元测试"""

import json
import tempfile
import os
import sys
sys.path.insert(0, os.path.dirname(__file__))

from ci_quality_gate import load_report, check_gate


def test_pass_rate_above_threshold():
    report = {"total": 100, "passed": 96, "failed": 4, "fatal_issues": 0}
    result = check_gate(report, threshold=0.95, fatal_threshold=0)
    assert result["approved"] is True
    assert result["pass_rate"] == 0.96
    print("✅ test_pass_rate_above_threshold PASSED")


def test_pass_rate_below_threshold():
    report = {"total": 100, "passed": 88, "failed": 12, "fatal_issues": 0}
    result = check_gate(report, threshold=0.95, fatal_threshold=0)
    assert result["approved"] is False
    assert result["blocked"] is True
    print("✅ test_pass_rate_below_threshold PASSED")


def test_fatal_issues_exceed():
    report = {"total": 100, "passed": 99, "failed": 1, "fatal_issues": 2}
    result = check_gate(report, threshold=0.95, fatal_threshold=0)
    assert result["approved"] is False
    assert "致命缺陷" in result["message"]
    print("✅ test_fatal_issues_exceed PASSED")


def test_zero_total():
    report = {"total": 0, "passed": 0, "failed": 0, "fatal_issues": 0}
    result = check_gate(report, threshold=0.95, fatal_threshold=0)
    assert result["approved"] is False
    assert result["error"] is True
    print("✅ test_zero_total PASSED")


def test_boundary_95_percent():
    # 刚好 95% 应当通过
    report = {"total": 100, "passed": 95, "failed": 5, "fatal_issues": 0}
    result = check_gate(report, threshold=0.95, fatal_threshold=0)
    assert result["approved"] is True
    print("✅ test_boundary_95_percent PASSED")


def test_load_json_report():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump({"total": 50, "passed": 49, "failed": 1, "fatal_issues": 0}, f)
        tmp_path = f.name

    try:
        report = load_report(tmp_path)
        assert report["total"] == 50
        assert report["passed"] == 49
        print("✅ test_load_json_report PASSED")
    finally:
        os.unlink(tmp_path)


def test_load_csv_report():
    csv_content = "id,status,severity,author,date\nCR-001,passed,low,张三,2026-04-07\nCR-002,failed,medium,李四,2026-04-07\nCR-003,passed,high,王五,2026-04-07"
    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
        f.write(csv_content)
        tmp_path = f.name

    try:
        report = load_report(tmp_path)
        assert report["total"] == 3
        assert report["passed"] == 2
        assert report["fatal_issues"] == 1
        print("✅ test_load_csv_report PASSED")
    finally:
        os.unlink(tmp_path)


if __name__ == "__main__":
    print("=" * 50)
    print("ci_quality_gate 单元测试")
    print("=" * 50)
    test_pass_rate_above_threshold()
    test_pass_rate_below_threshold()
    test_fatal_issues_exceed()
    test_zero_total()
    test_boundary_95_percent()
    test_load_json_report()
    test_load_csv_report()
    print("=" * 50)
    print("🎉 全部测试通过！")
