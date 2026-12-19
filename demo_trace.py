"""把一次 Y86-64 执行展开成便于讲解的“周期—指令—状态变化”表。

用法：
    python demo_trace.py test/asumr.yo
    python demo_trace.py test/asum.yo --limit 20

本脚本只调用 cpu.Y86Simulator，不改变模拟器的执行逻辑或 JSON 输出。
"""

import argparse
import contextlib
import io
import re
import struct
import sys

from cpu import Y86Simulator

MASK = (1 << 64) - 1


def signed64(value):
    value &= MASK
    return value - (1 << 64) if value & (1 << 63) else value


def load_disassembly(path):
    """从带注释的 .yo 中取每个指令地址对应的汇编文本。"""
    result = {}
    line_pattern = re.compile(
        r"^\s*(?:0x)?([0-9a-fA-F]+):\s*((?:[0-9a-fA-F]{2})+)\s*$"
    )
    with open(path, encoding="utf-8") as source:
        for line in source:
            left, sep, right = line.partition("|")
            if not sep:
                continue
            match = line_pattern.match(left)
            if not match:
                continue
            pc = int(match.group(1), 16)
            assembly = right.split("#", 1)[0].strip()
            assembly = re.sub(r"^[A-Za-z_.][A-Za-z0-9_.]*:\s*", "", assembly)
            if assembly:
                result[pc] = assembly
    return result


def dump_before_run(sim):
    """构造与 dump_state 格式相同的初态，用来计算第一周期的变化。"""
    registers = {
        name: signed64(sim.REG[index])
        for index, name in sorted(sim.REG_NAMES.items())
    }
    memory = {}
    for addr in range(0, sim.mem_size, 8):
        value = struct.unpack("<q", sim.memory[addr:addr + 8])[0]
        if value:
            memory[str(addr)] = value
    return registers, dict(sim.CC), memory


def format_change_lines(previous, current):
    changes = []
    old_regs, old_cc, old_mem = previous
    new_regs = current["REG"]
    new_cc = current["CC"]
    new_mem = current["MEM"]

    for name in new_regs:
        if new_regs[name] != old_regs[name]:
            changes.append(
                f"%{name}: 0x{old_regs[name] & MASK:016x} -> "
                f"0x{new_regs[name] & MASK:016x}"
            )
    if new_cc != old_cc:
        changes.append(
            f"CC: ZF={new_cc['ZF']} SF={new_cc['SF']} OF={new_cc['OF']}"
        )
    for address, value in new_mem.items():
        if old_mem.get(address, 0) != value:
            changes.append(
                f"MEM[0x{int(address):04x}] := 0x{value & MASK:016x}"
            )
    for address, value in old_mem.items():
        if address not in new_mem:
            changes.append(f"MEM[0x{int(address):04x}] := 0")
    return changes


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", help="带汇编注释的 .yo 文件")
    parser.add_argument("--limit", type=int, default=0, help="只显示前 N 个周期")
    args = parser.parse_args()

    sim = Y86Simulator()
    with open(args.program, encoding="utf-8") as source:
        sim.load_program(source)
    disassembly = load_disassembly(args.program)
    previous = dump_before_run(sim)

    with contextlib.redirect_stdout(io.StringIO()):
        sim.run()

    print(f"程序：{args.program}")
    print(f"{'周期':>4}  {'PC':>6}  {'执行的指令':<42} 本周期写回的变化")
    print("-" * 116)
    pc_before_cycle = 0
    for cycle, state in enumerate(sim.trace, 1):
        if args.limit and cycle > args.limit:
            break
        instruction = disassembly.get(pc_before_cycle, "<无汇编注释>")
        changes = format_change_lines(previous, state)
        if state["STAT"] != 1:
            changes.append({2: "STAT := HLT", 3: "STAT := ADR", 4: "STAT := INS"}.get(
                state["STAT"], f"STAT := {state['STAT']}"
            ))
        print(f"{cycle:>4}  0x{pc_before_cycle:04x}  {instruction:<42} "
              f"{'; '.join(changes) if changes else '-'}")
        previous = (state["REG"], state["CC"], state["MEM"])
        pc_before_cycle = state["PC"]

    final = sim.trace[-1]
    nonzero = {name: f"0x{value & MASK:016x}" for name, value in final["REG"].items()
               if value}
    print("-" * 116)
    print(f"共 {len(sim.trace)} 个周期；最终 PC=0x{final['PC']:x}，"
          f"STAT={final['STAT']}，CC={final['CC']}")
    print("非零寄存器：", ", ".join(f"{name}={value}" for name, value in nonzero.items()))


if __name__ == "__main__":
    main()
