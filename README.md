# Y86-64 Simulator (Python 框架)

## 简介

在本实验中，你将实现一个 Y86-64 指令集 CPU 模拟器。此仓库中，我们在 `cpu.py` 中已经为你搭建好了文件解析器（Parser）和主循环骨架。你的任务是补全各个执行阶段的核心数据通路逻辑。

```bash
.
├─ test/           # 测试指令文件 (.yo 机器码文件)
├─ answer/         # 指令执行的标准结果快照 (.json)
├─ test.py         # 自动化评测脚本：运行模拟器 + 严格比对结果
└─ cpu.py          # 你需要完善的模拟器源代码
```

## 测试方法

请确保在 Python 3 环境下运行。使用以下命令进行自动化测试与评分：

```bash
python test.py --bin "python cpu.py"
```

如果你只想测试单个文件以观察输出格式，可以使用标准输入重定向：
```bash
python cpu.py < test/abs-asum-cmov.yo
```

---

## 实验任务

为了通过所有测试用例，你需要在 `cpu.py` 相应的 `TODO` 处实现以下 Y86-64 核心指令集的逻辑：

- **数据传送指令**：`irmovq`, `rrmovq`, `mrmovq`, `rmmovq`
- **条件传送指令**：`cmovXX` (包括 `cmovle`, `cmovl`, `cmove`, `cmovne`, `cmovge`, `cmovg`)
- **算术与逻辑运算指令 (`OPq`)**：`addq`, `subq`, `andq`, `xorq`（需正确更新 `ZF`, `SF`, `OF` 条件码）
- **分支与跳转指令**：`jmp` (无条件跳转) 以及 `jXX` (条件跳转，如 `je`, `jne`, `jle` 等)
- **函数调用与栈操作**：`pushq`, `popq`, `call`, `ret`
- **系统控制**：`halt`, `nop`

完成后请把仓库链接提交至 E-Learning 平台。

你需要另行准备用于汇报的演示文稿，并单独提交到 E-Learning 平台的另一个作业上。

---

## 本仓库的完成情况

`cpu.py` 的六个阶段已经独立实现，保留模板原有的解析、内存、主循环和 JSON
输出格式不变。实现包括：12 类指令的字段选择与数据传递、64 位回绕、仅由 `OPq`
更新的 ZF/SF/OF、`cmovXX`/`jXX` 的条件判定、函数调用与栈操作，以及非法编码和
内存越界的 `INS`/`ADR`/`HLT` 状态处理。`pushq %rsp`、`popq %rsp` 和访存异常后
仍执行 `write_back` 等课程文档强调的语义均有专门的边界测试。

### 目录补充

| 文件 | 说明 |
|---|---|
| `cpu.py` | 已补全的六阶段 Y86-64 模拟器（本次唯一需要修改的模板源文件） |
| `verify_edge_cases.py` | 自行编写的 23 个边界测试方法，覆盖溢出与条件码、全部条件判断、异常编码、地址边界、栈与异常时机 |
| `demo_trace.py` | 自行编写的逐周期紧凑追踪工具，可用于汇报时演示 `asumr.yo` |
| `test.py`、`test/`、`answer/` | 课程提供的自动评测与 21 个标准快照，未改动 |
| `Y86-64-Simulator-实验报告.pdf` | 项目实验报告（17 页），随项目压缩包一并交付 |

### 运行与验证

在项目根目录（Python 3.12 或更新版本）执行：

```bash
python test.py --bin "python cpu.py"   # 官方自动评测
python verify_edge_cases.py            # 补充边界测试
python demo_trace.py test/asumr.yo     # 查看 63 周期的演示轨迹
```

本地运行结果：官方快照 **21 / 21** 全部通过；补充测试 **23 / 23**
个测试方法全部通过。`asumr.yo` 的演示结果为 63 个周期、`STAT=HLT`、
`%rax=0x0000abcdabcdabcd`、`%rsp=0x200`。

### 六个阶段的源码位置

| 阶段 | `cpu.py` 位置 | 主要输出 |
|---|---|---|
| `fetch` | 约 L97 | `icode`、`ifun`、`rA/rB`、`valC`、`valP`，并校验合法编码与取指边界 |
| `decode` | 约 L193 | `valA`、`valB`（栈操作隐式读取 `%rsp`） |
| `execute` | 约 L222 | `valE`、`Cnd`；仅 `OPq` 更新 `CC` |
| `memory_stage` | 约 L297 | 写入内存，或从内存读出 `valM` |
| `write_back` | 约 L322 | 按 E 端口、M 端口的顺序写回寄存器 |
| `update_pc` | 约 L357 | 按 `call`/`jXX`/`ret`/顺序执行选择下一条 PC |
