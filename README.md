# software-testing-skill

一套面向 AI 编程智能体（Codex / Claude Code / Antigravity 等）的**通用代码自动化测试与硬闸门 Skill**。

它把软件测试抽象为**三层结构**与**四个 AI 代码评测维度**，用**确定性脚本做项目探测与防偷懒硬闸门**，用**按需加载的专项 Profile** 覆盖具体技术栈，并与 `superpowers` 等开发纪律 Skill 正交配合：

- **`superpowers`（通用开发纪律）**：负责需求对齐、计划拆解、TDD、Worktree 隔离与系统排错；
- **`software-testing-skill`（本仓库，专项验证引擎）**：负责提测/合入前的风险分级、四维验证、专项压测与硬闸门裁决；
- **项目自有契约（各仓库 `AGENTS.md` + `.testing-rules.json`）**：沉淀项目专属枚举、架构红线与高危上下文规则，避免通用 Skill 与单一业务耦合。

---

## 核心特性

1. **四维评测体系**
   - **语义可信度**：核对枚举值、事件名、字段类型、接口契约与架构约束，防止“语法对但业务错”。
   - **上下文一致性**：对齐目标仓库统一日志、异常封装、返回结构、锁文件依赖版本及自定义项目规则（`.testing-rules.json`）。
   - **生成逻辑鲁棒性**：边界与畸形输入、属性模糊测试（Hypothesis 固定种子）、废弃 API 告警检查、退出条件与防死循环检查，输出**模块 × 维度风险热力图**而非依赖单次全绿。
   - **人机协作断点**：按 `git diff` 意图（新增 / 修 Bug / 重构 / 删行）分流测试，自动扫描被删除的保护性语句（权限、边界、异常处理、退出条件）强制复核。
2. **风险分级路由（L1 / L2 / L3）**
   - **L1 低风险**（文案/样式/纯工具函数）：秒级静态检查 + 上下文快扫 + 关联单测；
   - **L2 中风险**（常规接口/普通 UI）：标准五阶段 + 边界与扰动测试；
   - **L3 高风险**（权限/隐私/资金/安全/核心算法/DB 变更）：全量鲁棒性 + 属性/差分测试 + **删行复核** + 人工评审。
3. **首批 4 个可执行专项 Profile（按需加载，省上下文）**
   - `profiles/python-web-api.md`：Flask / FastAPI / Django 接口、多租户越权、并发幂等、DB 基线
   - `profiles/ai-rag-agent.md`：RAG 正负例引用回归、防同主体换属性误引、防注入、Stub 与 Live 严格分账
   - `profiles/frontend-ui.md`：关键路径 E2E（Playwright）、空/载/错/超时四态、控制台零静默报错、响应式
   - `profiles/algorithm-opt.md`：独立可行性校验器（不信任求解器自报 cost）、小规模精确解差分、无解与退化边界、迭代退出条件

---

## 目录结构

```text
software-testing/
├── SKILL.md                          # 总控入口：风险分级路由 + 5 阶段执行流 + Profile 路由
├── core/
│   ├── workflow.md                   # 写测分离、语义/上下文锚定、Diff 意图与删行复核、环境隔离
│   └── anti-cheating.md              # 反 AI 测试偷懒红线、一致性规则、P0-P2 分级与放行门槛
├── profiles/
│   ├── python-web-api.md             # Python Web API 专项检查清单
│   ├── ai-rag-agent.md               # AI 智能体与 RAG 专项检查清单
│   ├── frontend-ui.md                # 前端 UI 与交互专项检查清单
│   └── algorithm-opt.md              # 算法与组合优化专项检查清单
├── templates/
│   └── test-report.md                # 证据导向测试报告模板（含风险热力图与删行复核表）
├── scripts/
│   ├── detect_project.py             # 确定性项目画像探测与风险等级建议（仅依赖 Python 标准库）
│   └── gate_check.py                 # 硬闸门：反作弊扫描 + 项目规则 + 删行检测 + 真实命令执行
├── examples/
│   └── testing-rules.example.json    # 项目级 5 条高危上下文规则示例（可复制为 .testing-rules.json）
└── tests/
    └── test_scripts.py               # 本仓库脚本自测（python3 -m unittest 即可运行）
```

---

## 快速开始

### 1. 下载并挂载为跨工具 Skill

**方式 A：通用一键安装（推荐，支持 Codex / Claude Code / Antigravity 等）**

```bash
npx skills add 23e-63/software-testing-skill
```

**方式 B：Git 克隆并软链挂载（不依赖 Node，方便 `git pull` 更新）**

```bash
# 下载到统一本地目录
git clone https://github.com/23e-63/software-testing-skill.git ~/skills/software-testing

# 按你使用的 AI 编程工具软链到对应全局 Skills 目录（可按需多选）：
# Antigravity 全局
mkdir -p ~/.gemini/config/skills && ln -s ~/skills/software-testing ~/.gemini/config/skills/software-testing

# Codex 全局
mkdir -p ~/.agents/skills && ln -s ~/skills/software-testing ~/.agents/skills/software-testing

# Claude Code 全局
mkdir -p ~/.claude/skills && ln -s ~/skills/software-testing ~/.claude/skills/software-testing
```

如果只想挂在**单个项目**里（团队共享），在项目根目录执行：

```bash
git clone https://github.com/23e-63/software-testing-skill.git .agents/skills/software-testing
```

**方式 C：无 Git 环境下载 ZIP**

```bash
curl -L https://github.com/23e-63/software-testing-skill/archive/refs/heads/main.zip -o software-testing-skill.zip && unzip software-testing-skill.zip
```

- 仓库主页：https://github.com/23e-63/software-testing-skill
- `SKILL.md` 直链：https://raw.githubusercontent.com/23e-63/software-testing-skill/main/SKILL.md

### 2. 在目标项目里使用探测与硬闸门脚本

脚本仅依赖 Python 3.9+ 标准库，无需额外安装依赖：

```bash
# 第一步：探测项目技术栈、契约文档与建议风险等级 (L1/L2/L3)
python3 ~/skills/software-testing/scripts/detect_project.py /path/to/your-repo --base main

# 第二步：运行硬闸门（内置反作弊 + 项目 .testing-rules.json + 删行保护扫描 + 真实测试命令）
python3 ~/skills/software-testing/scripts/gate_check.py \
  --repo /path/to/your-repo \
  --base main \
  --strict-scan \
  --cmd "pytest -q"
```

### 3. 为具体项目接入自定义高危规则

复制 `examples/testing-rules.example.json` 到你的业务仓库根目录并重命名为 `.testing-rules.json`，按项目实际日志/ORM/密钥/安全规范裁剪规则，`gate_check.py` 会自动读取并在 `--strict-scan` 模式下阻断 `error` 级违规。

### 4. 运行本仓库自测

```bash
python3 -m unittest discover -s tests -v
```

---

## License

[MIT](./LICENSE)
