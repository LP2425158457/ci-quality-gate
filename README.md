# ci-quality-gate

> CI/CD 质量门禁 Skill + Jira 层级验证
> 
> 用于：在构建流水线启动前校验代码审核通过率，同时对 Jira Epic→Story→Task 链路做字段级自动化测试。

---

## 目录结构

```
ci-quality-gate/
├── SKILL.md                              # Skill 说明文档
├── README.md                              # 本文件
└── scripts/
    ├── ci_quality_gate.py                 # 核心脚本：质量门禁 + Jira 更新
    ├── test_ci_quality_gate.py            # 单元测试（质量门禁逻辑）
    ├── test_jira_hierarchy.py              # Jira Epic→Story→Task 层级测试
    └── reports/
        ├── code_review_pass.json           # 示例：通过
        └── code_review_fail.json           # 示例：拒绝
```

---

## 快速开始

### 1. 质量门禁测试

```bash
# 安装依赖
pip install requests jira

# 门禁放行测试
python scripts/ci_quality_gate.py --report_path scripts/reports/code_review_pass.json
# ✅ 门禁放行  通过率：96.0% ≥ 95.0%

# 门禁拒绝测试
python scripts/ci_quality_gate.py --report_path scripts/reports/code_review_fail.json
# ❌ 门禁拒绝（退出码=1）
```

### 2. Jira 层级链路测试

```bash
# Mock 模式（本地，无需 Jira 环境）
python scripts/test_jira_hierarchy.py
# 7/7 通过 ✅

# 真实 Jira 模式
export JIRA_URL="https://xxx.atlassian.net"
export JIRA_USER="your-email@company.com"
export JIRA_TOKEN="your-api-token"
export JIRA_EPIC_KEY="EPIC-1"
export JIRA_MOCK_MODE=false
python scripts/test_jira_hierarchy.py
```

---

## 交付清单

### 质量门禁（ci_quality_gate.py）

| 编号 | 测试项 | 说明 |
|------|--------|------|
| 1 | 通过率门禁 | 审核通过率 ≥ 阈值（默认 95%） |
| 2 | 致命缺陷门禁 | 致命缺陷数 ≤ 阈值（默认 0） |
| 3 | JSON 报告解析 | 支持 code review report JSON |
| 4 | CSV 报告解析 | 支持 code review report CSV |
| 5 | 飞书通知 | 拒绝时自动推送飞书卡片 |
| 6 | Jira 评论 | 通过/拒绝后写入 Jira 评论 |
| 7 | Jira 状态流转 | 通过/拒绝后流转到指定状态 |

### Jira 层级验证（test_jira_hierarchy.py）

| 编号 | 测试项 | 类型 | 说明 |
|------|--------|------|------|
| 1 | 必填字段校验 | 正向 | Epic/Story/Task 必填字段非空 |
| 2 | 字段长度校验 | 正向 | 摘要 ≤ 200 字符 |
| 3 | Story Points 汇总 | 正向 | Epic SP = Σ 子 Story SP |
| 4 | Task 工时汇总 | 正向 | Story SP（人天）× 8 = Σ Task 小时 |
| 5 | 优先级继承 | 异常 | Epic High → Story 不应 Low |
| 6 | 层级完整性 | 异常 | Story.parent ∈ Epics，Task.parent ∈ Stories |
| 7 | 重复子节点 | 异常 | 同一父节点下无重复 summary |

---

## 完整 CI/CD 流水线集成

```bash
# .gitlab-ci.yml 片段
quality-gate:
  script:
    # Step 1: 代码审核报告生成（由代码审核机器人产出）
    - export CI_REVIEW_REPORT="./reports/review.json"

    # Step 2: Jira 层级验证（需求审核机器人输出验证）
    - python scripts/test_jira_hierarchy.py --mode json > hierarchy_result.json
    - if [ $(cat hierarchy_result.json | jq '.all_passed') = "false" ]; then exit 1; fi

    # Step 3: 质量门禁
    - python scripts/ci_quality_gate.py \
        --report_path $CI_REVIEW_REPORT \
        --threshold 0.95 \
        --jira_issue $JIRA_ISSUE \
        --transition_on_pass "待发布" \
        --transition_on_fail "代码质量待改进" \
        --feishu_webhook $FEISHU_WEBHOOK \
        --mode json

build:
  needs: [quality-gate]
  script:
    - echo "构建中..."
```

---

## Jira 配置

### 环境变量

```bash
# Jira 连接
export JIRA_URL="https://xxx.atlassian.net"
export JIRA_USER="your-email@company.com"
export JIRA_TOKEN="your-api-token"

# 门禁更新
export JIRA_ISSUE="ABC-123"                          # 默认更新的 Issue
export JIRA_TRANSITION_PASS="待发布"                 # 通过时流转
export JIRA_TRANSITION_FAIL="代码质量待改进"          # 拒绝时流转

# 层级测试
export JIRA_EPIC_KEY="EPIC-1"                        # 要测试的 Epic
export JIRA_MOCK_MODE=false                           # false=真实 Jira

# 飞书通知
export FEISHU_WEBHOOK="https://open.feishu.cn/..."
```

### Jira 自定义字段（可选）

```bash
# 通过率字段（需在 Jira 中创建 Number 类型自定义字段）
export JIRA_PASS_RATE_FIELD="customfield_10020"
```

---

## 测试

```bash
# 全部测试
python scripts/test_ci_quality_gate.py
python scripts/test_jira_hierarchy.py

# 输出 JSON 格式（供 CI/CD 解析）
python scripts/test_jira_hierarchy.py --mode json
python scripts/ci_quality_gate.py --report_path scripts/reports/code_review_pass.json --mode json
```
