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
│   ├── repo_files.py                 # 仓库文件遍历与扫描范围限制
│   ├── git_baseline.py               # 探测与验收共用的 Git 比较逻辑
│   └── gate_check.py                 # 硬闸门：反作弊扫描 + 项目规则 + 删行检测 + 真实命令执行
├── examples/
│   └── testing-rules.example.json    # 项目级 5 条高危上下文规则示例（可复制为 .testing-rules.json）
├── .github/ci-base.sh                # 从 PR 或 push 事件确定比较基线
└── tests/                            # 运行 python3 -m unittest discover -s tests -v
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

**方式 C：按完整提交 SHA 下载 ZIP**

安装或更新会从发布者仓库获取技能。需要可复现安装时，先核对提交和源文件，将选定的 40 位 SHA 写入环境变量 `SKILL_COMMIT`，再下载对应快照。

```bash
if [[ ! ${SKILL_COMMIT:-} =~ ^[[:xdigit:]]{40}$ ]]; then
  echo "请设置 SKILL_COMMIT 为已核对的 40 位提交 SHA" >&2
  exit 1
fi
curl --fail --location "https://github.com/23e-63/software-testing-skill/archive/${SKILL_COMMIT}.zip" -o software-testing-skill.zip && unzip software-testing-skill.zip
```

- 仓库主页：https://github.com/23e-63/software-testing-skill
- `SKILL.md` 直链：https://raw.githubusercontent.com/23e-63/software-testing-skill/main/SKILL.md

### 2. 在目标项目里使用探测与硬闸门脚本

脚本使用 Python 3.9+ 标准库。合入验收还需要 Git、可读取的比较基线和目标项目的测试环境。使用能解析目标项目语法的 Python 运行扫描。

```bash
repo=/path/to/your-repo
skill=~/skills/software-testing
# 本地审查分支时，使用目标分支与当前提交的共同祖先
base=$(git -C "$repo" merge-base main HEAD) || exit 1
python3 "$skill/scripts/detect_project.py" "$repo" --base "$base"
python3 "$skill/scripts/gate_check.py" --repo "$repo" --base "$base" --cmd "pytest -q"
```

将示例中的 `pytest -q` 替换为目标仓库的实际测试命令。探测结果的 `profile_evidence` 和 `runner_evidence` 列出触发识别的依赖、配置或源码路径。只审查本地未提交变更时，两条命令可以使用 `--base HEAD`。本仓库 CI 检出 PR 头提交，以它和事件中目标提交的共同祖先为基线。push 使用事件的 `before`，创建分支时使用空树。基线无法取得时 CI 失败。

| 用途 | 调用 | 验收含义 |
|---|---|---|
| 合入验收（默认） | `gate_check.py --repo . --base <ref> --cmd "<测试命令>"` | 完成规则扫描、基线比较，所有命令成功且无 error 违规时，`gate_passed` 为 `true` |
| 仅扫描 | `gate_check.py --repo . --scan-only` | 可用于无 Git 的源码目录。退出码 0 表示扫描成功且无 error，`gate_passed` 为 `null`。可加 `--base` 生成删行清单 |

两种模式都用非零退出码报告失败，原有 `--strict-scan` 仍可传入。验收至少需要一条非空 `--cmd`，可以重复传入以逐条记录退出码；标准 `unittest` 摘要显示执行 0 项也会阻断。报告分别记录规则加载、扫描、比较和命令状态。`deleted_guard_lines` 包含全部待复核行，最终放行按 [放行标准](core/anti-cheating.md) 记录人工结论。

`--cmd` 用 POSIX 引号拆分一个程序及其参数，直接启动子进程。包含空格的参数请加引号，多条测试使用重复的 `--cmd`。原先使用管道或重定向的流程应改为独立命令，或由已审阅的项目测试脚本实现。测试进程继承当前运行环境的权限；审查陌生项目时，在无生产凭据的隔离环境运行测试。

默认报告保留规则、文件、行号、命令序号、退出码、耗时和可识别的 `unittest_counts`。调试可信项目时，可显式加 `--include-details` 查看脱敏的源码片段、命令文本和末尾输出。探测与闸门 JSON 中的 `evidence_trust` 表示项目内容仅供分析。使用调用方已知的命令填写验收报告。

### 3. 为具体项目接入自定义高危规则

把 `examples/testing-rules.example.json` 复制到目标仓库根目录的 `.testing-rules.json`，按项目实际规范裁剪。默认文件缺省时照常使用内置规则，报告标为 `not_configured`。已有文件损坏、规则格式错误或显式指定的 `--rules` 路径不存在，都会阻断检查。

每条规则需要唯一的 `id` 和逐行匹配的正则 `pattern`。`severity` 可取 `error`（默认）或 `warn`，`extensions` 和 `exclude_paths` 是可选字符串数组。凭据类规则设置 `"sensitive": true`，详细模式会整行遮蔽命中内容，包括同一行的其他违规、删行片段、命令和输出摘要。常见密钥赋值与认证头具有内置遮蔽，兼容旧版示例。详细模式仍可能包含无标识的敏感值，仅在适合查看原始项目数据的环境使用。

### 4. 运行本仓库自测

```bash
python3 -m unittest discover -s tests -v
```

---

## License

[MIT](./LICENSE)
