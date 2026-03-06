# Task 91: 质量 — Ruff 规则扩展与代码规范强化

## 方向
代码质量

## 优先级
P3

## 预估
0.5d

## 目标
扩展 Ruff lint 规则集，增加 bugbear（B）、bandit 安全（S）、simplify（SIM）等规则，并修复新规则发现的问题。

## 背景
当前 Ruff 仅启用 `E/F/I/N/W/UP` 共 6 类规则，缺少：
- **B (flake8-bugbear)** — 常见 bug 模式检测（如可变默认参数）
- **S (bandit)** — 安全漏洞检测（如 SQL 注入、硬编码密码）
- **SIM (simplify)** — 代码简化建议
- **PT (pytest-style)** — 测试代码规范
- **RUF** — Ruff 原生规则
- **C4 (comprehensions)** — 推导式优化

## 改动范围
- `pyproject.toml` — 扩展规则
- 各源文件 — 修复新规则发现的问题

## 实现要点

### 1. 分阶段启用规则
```toml
[tool.ruff.lint]
select = [
    "E", "F", "I", "N", "W", "UP",   # 现有
    "B",                                # bugbear
    "S",                                # bandit 安全
    "SIM",                              # 代码简化
    "PT",                               # pytest 规范
    "RUF",                              # Ruff 原生
    "C4",                               # 推导式
    "TCH",                              # type-checking imports
    "PIE",                              # misc checks
]
ignore = [
    "E501",                             # 行长度（已由 line-length=120 控制）
    "S101",                             # assert 使用（测试中需要）
    "S603", "S607",                     # subprocess 调用（按需忽略）
    "B008",                             # function call in default arg（FastAPI Depends）
]

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S106"]          # 测试中允许 assert 和硬编码密码
```

### 2. 预期发现的问题类型
| 规则 | 预期问题 | 修复方式 |
|------|----------|----------|
| B006 | 可变默认参数 `def f(x=[])` | 改为 `None` + 内部初始化 |
| B007 | 未使用的循环变量 | 改为 `_` |
| S105 | 硬编码密码字符串 | 改为环境变量 |
| S608 | SQL 字符串拼接 | 确认已用参数化查询 |
| SIM102 | 可合并的 if 语句 | 合并嵌套 if |
| SIM108 | 三元表达式简化 | 使用三元表达式 |
| C4 | 不必要的 list() 调用 | 使用推导式 |

### 3. 执行策略
1. 先 `ruff check --select B,S,SIM,PT,RUF,C4` 统计问题数量
2. 按问题类型分批修复
3. 每批修复后运行测试确认无破坏
4. 最后更新 `pyproject.toml` 正式启用

## 验收标准
- [ ] `pyproject.toml` 新增至少 B/S/SIM/RUF 规则
- [ ] `ruff check marsagent/ tests/` 零 error
- [ ] 所有安全告警（S 系列）已审查并处理（修复或显式忽略）
- [ ] 所有现有测试通过
