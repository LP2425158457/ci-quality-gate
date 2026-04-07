# SKILL.md - ci-quality-gate

## 简介

CI/CD 质量门禁 Skill。在构建流水线启动前，校验代码审核报告中的通过率是否达标（默认 ≥95%），不达标则阻塞构建；同时自动更新 Jira Issue 状态并发送飞书通知。

## 功能

1. **读取代码审核报告**（支持 JSON / CSV 格式）
2. **解析审核数据**：总审核数、通过数、致命缺陷数等
3. **质量门禁校验**：与阈值比较，决定通过或拒绝
4. **Jira Issue 更新**：通过后自动添加评论、流转状态
5. **飞书通知**：门禁拒绝时推送告警

---

## 使用方式

### 基础用法

```bash
python scripts/ci_quality_gate.py --report_path ./reports/review.json
```

### 完整参数

```bash
python scripts/ci_quality_gate.py \
  --report_path  ./reports/code_review.json \
  --threshold    0.95 \
  --fatal_threshold 0 \
  --jira_issue   ABC-123 \
  --transition_on_pass  "待发布" \
  --transition_on_fail  "代码质量待改进" \
  --feishu_webhook "https://open.feishu.cn/..." \
  --mode json
```

### 参数说明

| 参数 | 环境变量 | 默认值 | 说明 |
|------|---------|--------|------|
| `--report_path` | - | ✅必填 | 代码审核报告路径（JSON/CSV） |
| `--threshold` | - | 0.95 | 通过率阈值（0.0~1.0） |
| `--fatal_threshold` | - | 0 | 允许的致命缺陷数上限 |
| `--jira_issue` | `JIRA_ISSUE` | 空 | Jira Issue Key（如 ABC-123） |
| `--transition_on_pass` | `JIRA_TRANSITION_PASS` | 空 | 通过时的状态流转名称 |
| `--transition_on_fail` | `JIRA_TRANSITION_FAIL` | 空 | 拒绝时的状态流转名称 |
| `--feishu_webhook` | `FEISHU_WEBHOOK` | 空 | 飞书 Webhook（拒绝时通知） |
| `--mode` | - | text | 输出格式：`text` 或 `json` |

---

## Jira 集成

### 环境变量配置

```bash
export JIRA_URL="https://your-company.atlassian.net"
export JIRA_USER="your-email@company.com"
export JIRA_TOKEN="your-api-token"        # https://id.atlassian.com/manage-profile/security/api-tokens
export JIRA_PROJECT="ABC"                  # 项目 KEY（用于 context）
export JIRA_ISSUE="ABC-123"               # 默认 Issue Key
export JIRA_TRANSITION_PASS="待发布"      # 通过时的状态
export JIRA_TRANSITION_FAIL="代码质量待改进"  # 拒绝时的状态
export FEISHU_WEBHOOK="https://open.feishu.cn/..."
```

### Jira 更新行为

1. **添加评论**：门禁结果（通过率、阈值、致命缺陷数）写入 Issue 评论
2. **状态流转**：通过/拒绝时调用对应的 Transition（如 "待发布" / "代码质量待改进"）
3. **自定义字段**：可通过 `JIRA_PASS_RATE_FIELD` 更新通过率字段（可选）

### Jira 审批流示例

```
需求 Story (ABC-10)  →  开发中
                          ↓ 代码 MR 审核
                       ci-quality-gate（通过率 ≥ 95%？）
                          ↓
                    ✅ 通过 → 添加评论 → Transition: "待发布"
                    ❌ 拒绝 → 添加评论 → Transition: "代码质量待改进" → 飞书通知
```

---

## GitLab CI 集成示例

```yaml
# .gitlab-ci.yml
stages:
  - quality-gate
  - build
  - deploy

code-review-gate:
  stage: quality-gate
  script:
    - python scripts/ci_quality_gate.py
        --report_path $CI_REVIEW_REPORT
        --threshold 0.95
        --jira_issue $JIRA_ISSUE
        --transition_on_pass "待发布"
        --transition_on_fail "代码质量待改进"
        --feishu_webhook $FEISHU_WEBHOOK
        --mode json
  artifacts:
    reports:
      json: gate-report.json
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"

build:
  stage: build
  needs: [code-review-gate]
  script:
    - echo "开始构建..."
  rules:
    - if: $CI_COMMIT_REF_NAME == "main"
```

---

## GitHub Actions 集成示例

```yaml
jobs:
  quality-gate:
    steps:
      - name: Run CI Quality Gate
        env:
          JIRA_ISSUE: ${{ env.JIRA_ISSUE }}
          JIRA_URL: ${{ secrets.JIRA_URL }}
          JIRA_USER: ${{ secrets.JIRA_USER }}
          JIRA_TOKEN: ${{ secrets.JIRA_TOKEN }}
          JIRA_TRANSITION_PASS: "待发布"
          FEISHU_WEBHOOK: ${{ secrets.FEISHU_WEBHOOK }}
        run: |
          python scripts/ci_quality_gate.py \
            --report_path ./reports/review.json \
            --threshold 0.95 \
            --mode json >> $GITHUB_OUTPUT

  build:
    needs: quality-gate
    if: fromJson(needs.quality-gate.outputs.result).approved == true
    steps:
      - run: echo "构建中..."
```

---

## 输入格式

### JSON 格式报告

```json
{
  "total": 100,
  "passed": 96,
  "failed": 4,
  "fatal_issues": 0,
  "details": [
    { "id": "CR-001", "status": "passed", "severity": "low", "author": "张三" }
  ]
}
```

### CSV 格式报告

```csv
id,status,severity,author,date
CR-001,passed,low,张三,2026-04-07
CR-002,failed,medium,李四,2026-04-07
CR-003,passed,high,王五,2026-04-07
```

---

## 输出示例

### text 模式

```
✅ 门禁放行  通过率：96.0% ≥ 95.0%  致命缺陷：0
   总审核数：100   通过：96   未通过：4   致命缺陷：0
   Jira 更新：✅ ABC-123
```

### json 模式

```json
{
  "approved": true,
  "pass_rate": 0.96,
  "threshold": 0.95,
  "total": 100,
  "passed": 96,
  "failed": 4,
  "fatal_issues": 0,
  "message": "✅ 门禁放行  通过率：96.0% ≥ 95.0%  致命缺陷：0",
  "blocked": false,
  "jira_updated": true
}
```

---

## 依赖

```bash
pip install requests jira
```

## 扩展规则（TODO）

| 规则 | 字段 | 默认阈值 |
|------|------|--------|
| 通过率 | pass_rate | ≥ 95% |
| 致命缺陷 | fatal_issues | = 0 |
| 覆盖率 | coverage | ≥ 80% |
| 构建时长 | duration | ≤ 10min |
