"""额外的边界用例。

官方 test.py 会与课程提供的 trace 快照比对；本文件用手工构造的机器码
检查课程文档特别强调、但公开快照不一定全部覆盖的语义。

运行：python verify_edge_cases.py
"""

import io
import itertools
import struct
import unittest
from contextlib import redirect_stdout

from cpu import (
    ADR, AOK, HLT, INS, RNONE, RSP, RAX, RBX, RCX, RDX,
    I_HALT, I_NOP, I_RRMOVQ, I_IRMOVQ, I_RMMOVQ, I_MRMOVQ,
    I_ALU, I_JMP, I_CALL, I_RET, I_PUSHQ, I_POPQ,
    Y86Simulator,
)

MASK = (1 << 64) - 1
MIN = 1 << 63
MAX = MIN - 1

REG_WORDS = {I_RRMOVQ, I_IRMOVQ, I_RMMOVQ, I_MRMOVQ, I_ALU, I_PUSHQ, I_POPQ}
IMM_WORDS = {I_IRMOVQ, I_RMMOVQ, I_MRMOVQ, I_JMP, I_CALL}


def encode(icode, ifun=0, rA=RNONE, rB=RNONE, imm=None):
    """按 Y86-64 的小端编码格式生成一条指令。"""
    code = bytearray([(icode << 4) | ifun])
    if icode in REG_WORDS:
        code.append((rA << 4) | rB)
    if icode in IMM_WORDS:
        code.extend(struct.pack("<Q", (imm or 0) & MASK))
    return bytes(code)


def run_image(code, patches=None, regs=None, cc=None, start_pc=0):
    """把机器码装进内存并运行，吞掉模拟器的 JSON 输出。"""
    sim = Y86Simulator()
    sim.memory[:len(code)] = bytes(code)
    for addr, data in (patches or {}).items():
        sim.memory[addr:addr + len(data)] = data
    for index, value in (regs or {}).items():
        sim.REG[index] = value & MASK
    if cc is not None:
        sim.CC.update(cc)
    sim.PC = start_pc
    with redirect_stdout(io.StringIO()):
        sim.run()
    return sim


def run_alu(ifun, a, b):
    """计算 b op a；Y86 的二元 ALU 指令把 rA 写在前面、rB 写在后面。"""
    code = (
        encode(I_IRMOVQ, rA=RNONE, rB=RAX, imm=a)
        + encode(I_IRMOVQ, rA=RNONE, rB=RBX, imm=b)
        + encode(I_ALU, ifun, rA=RAX, rB=RBX)
        + encode(I_HALT)
    )
    return run_image(code)


CONDITIONS = [
    lambda z, s, o: True,
    lambda z, s, o: z or (s ^ o),
    lambda z, s, o: s ^ o,
    lambda z, s, o: z,
    lambda z, s, o: not z,
    lambda z, s, o: not (s ^ o),
    lambda z, s, o: not (s ^ o) and not z,
]


class ControlAndValidityTests(unittest.TestCase):
    def test_halt_is_recorded_without_advancing_pc(self):
        sim = run_image(encode(I_HALT))
        self.assertEqual(len(sim.trace), 1)
        self.assertEqual(sim.PC, 0)
        self.assertEqual(sim.STAT, HLT)
        self.assertEqual(sim.trace[0]["STAT"], HLT)

    def test_nop_advances_to_halt_and_keeps_internal_state(self):
        sim = run_image(encode(I_NOP) + encode(I_HALT))
        self.assertEqual(len(sim.trace), 2)
        self.assertEqual((sim.trace[0]["PC"], sim.trace[0]["STAT"]), (1, AOK))
        self.assertEqual((sim.PC, sim.STAT), (1, HLT))
        self.assertEqual(sim.CC, {"ZF": 1, "SF": 0, "OF": 0})

    def test_every_invalid_opcode_nibble_stops_with_ins(self):
        for opcode in (0xC0, 0xD7, 0xE3, 0xFF):
            with self.subTest(opcode=hex(opcode)):
                sim = run_image(bytes([opcode]))
                self.assertEqual(len(sim.trace), 1)
                self.assertEqual((sim.PC, sim.STAT), (0, INS))
                self.assertTrue(all(value == 0 for value in sim.REG.values()))

    def test_invalid_function_codes_are_illegal_instructions(self):
        cases = [
            (I_HALT, 1), (I_NOP, 1), (I_RRMOVQ, 7), (I_RRMOVQ, 15),
            (I_IRMOVQ, 1), (I_RMMOVQ, 1), (I_MRMOVQ, 1),
            (I_ALU, 4), (I_ALU, 15), (I_JMP, 7), (I_JMP, 15),
            (I_CALL, 1), (I_RET, 1), (I_PUSHQ, 1), (I_POPQ, 1),
        ]
        for icode, ifun in cases:
            with self.subTest(icode=icode, ifun=ifun):
                sim = run_image(bytes([(icode << 4) | ifun]))
                self.assertEqual(len(sim.trace), 1)
                self.assertEqual((sim.PC, sim.STAT), (0, INS))

    def test_reserved_register_fields_are_rejected(self):
        cases = [
            (I_RRMOVQ, 0, RNONE, RAX), (I_RRMOVQ, 0, RAX, RNONE),
            (I_IRMOVQ, 0, RAX, RCX), (I_IRMOVQ, 0, RNONE, RNONE),
            (I_RMMOVQ, 0, RNONE, RAX), (I_RMMOVQ, 0, RAX, RNONE),
            (I_MRMOVQ, 0, RNONE, RAX), (I_MRMOVQ, 0, RAX, RNONE),
            (I_ALU, 0, RNONE, RAX), (I_ALU, 0, RAX, RNONE),
            (I_PUSHQ, 0, RNONE, RNONE), (I_PUSHQ, 0, RAX, RAX),
            (I_POPQ, 0, RAX, RAX), (I_POPQ, 0, RNONE, RNONE),
        ]
        for icode, ifun, rA, rB in cases:
            with self.subTest(icode=icode, rA=rA, rB=rB):
                body = bytes([(icode << 4) | ifun, (rA << 4) | rB])
                if icode in IMM_WORDS:
                    body += b"\x00" * 8
                sim = run_image(body)
                self.assertEqual(len(sim.trace), 1)
                self.assertEqual((sim.PC, sim.STAT), (0, INS))

    def test_truncated_immediate_during_fetch_is_adr(self):
        sim = Y86Simulator()
        sim.memory[8190:8192] = bytes([0x30, 0xF0])  # irmovq 的寄存器字节齐全
        sim.PC = 8190
        with redirect_stdout(io.StringIO()):
            sim.run()
        self.assertEqual(len(sim.trace), 1)
        self.assertEqual((sim.PC, sim.STAT), (8190, ADR))
        self.assertTrue(all(value == 0 for value in sim.REG.values()))

    def test_sequential_fetch_just_past_memory_is_adr(self):
        sim = Y86Simulator()
        sim.memory[8191] = 0x10  # 最后一条是 nop，执行后 PC 顺序加一
        sim.PC = 8191
        with redirect_stdout(io.StringIO()):
            sim.run()
        self.assertEqual(len(sim.trace), 2)
        self.assertEqual((sim.trace[0]["PC"], sim.trace[0]["STAT"]), (8192, AOK))
        self.assertEqual((sim.PC, sim.STAT), (8192, ADR))

    def test_jump_to_outside_memory_is_adr_on_next_fetch(self):
        sim = run_image(encode(I_JMP, imm=9000) + encode(I_HALT))
        self.assertEqual(len(sim.trace), 2)
        self.assertEqual((sim.trace[0]["PC"], sim.trace[0]["STAT"]), (9000, AOK))
        self.assertEqual((sim.PC, sim.STAT), (9000, ADR))


class MovAndArithmeticTests(unittest.TestCase):
    def test_rmmovq_then_mrmovq_round_trip_little_endian(self):
        value = 0x0123456789ABCDEF
        code = (
            encode(I_RMMOVQ, rA=RAX, rB=RBX, imm=0x100)
            + encode(I_MRMOVQ, rA=RCX, rB=RBX, imm=0x100)
            + encode(I_HALT)
        )
        sim = run_image(code, regs={RAX: value, RBX: 0x20})
        self.assertEqual(sim.STAT, HLT)
        self.assertEqual(sim.REG[RCX], value)
        self.assertEqual(sim.memory[0x120:0x128], struct.pack("<Q", value))
        self.assertEqual([s["PC"] for s in sim.trace], [10, 20, 20])

    def test_effective_address_wraps_modulo_2_to_64(self):
        value = 0xCAFEBABE12345678
        code = (
            encode(I_MRMOVQ, rA=RCX, rB=RBX, imm=0x60)
            + encode(I_HALT)
        )
        sim = run_image(
            code,
            patches={0x40: struct.pack("<Q", value)},
            regs={RBX: 0xFFFFFFFFFFFFFFE0},
        )
        self.assertEqual(sim.STAT, HLT)
        self.assertEqual(sim.REG[RCX], value)

    def test_eight_byte_access_ending_at_memory_limit_is_valid(self):
        value = 0x0102030405060708
        code = encode(I_RMMOVQ, rA=RAX, rB=RBX, imm=0) + encode(I_HALT)
        sim = run_image(code, regs={RAX: value, RBX: 8184})
        self.assertEqual(sim.STAT, HLT)
        self.assertEqual(sim.memory[8184:8192], struct.pack("<Q", value))

    def test_alu_results_and_all_three_condition_codes(self):
        cases = [
            # ifun, a, b, expected b op a, ZF, SF, OF
            (0, MAX, 1, MIN, 0, 1, 1),             # 正溢出
            (0, MIN, MASK, MAX, 0, 0, 1),          # 负溢出
            (0, MASK, 1, 0, 1, 0, 0),              # 回绕到零但不溢出
            (0, 2, 3, 5, 0, 0, 0),                 # 普通加法
            (1, MASK, MAX, MIN, 0, 1, 1),          # MAX - (-1)
            (1, 1, MIN, MAX, 0, 0, 1),             # MIN - 1
            (1, 5, 3, MASK - 1, 0, 1, 0),          # 3 - 5 = -2
            (1, 7, 7, 0, 1, 0, 0),                 # 结果为零
            (2, MIN, MASK, MIN, 0, 1, 0),          # andq
            (3, MASK, MASK, 0, 1, 0, 0),           # xorq 为零
            (3, MIN, MAX, MASK, 0, 1, 0),          # xorq 为负
        ]
        for ifun, a, b, expected, zf, sf, of in cases:
            with self.subTest(ifun=ifun, a=hex(a), b=hex(b)):
                sim = run_alu(ifun, a, b)
                self.assertEqual(sim.REG[RBX], expected)
                self.assertEqual((sim.CC["ZF"], sim.CC["SF"], sim.CC["OF"]),
                                 (zf, sf, of))

    def test_logical_alu_clears_overflow_from_an_earlier_add(self):
        prefix = (
            encode(I_IRMOVQ, rA=RNONE, rB=RAX, imm=MAX)
            + encode(I_IRMOVQ, rA=RNONE, rB=RBX, imm=1)
            + encode(I_ALU, 0, rA=RAX, rB=RBX)  # 先制造 OF=1
        )
        sim = run_image(prefix + encode(I_ALU, 2, rA=RBX, rB=RBX) + encode(I_HALT))
        self.assertEqual(sim.REG[RBX], MIN)
        self.assertEqual((sim.CC["ZF"], sim.CC["SF"], sim.CC["OF"]), (0, 1, 0))

        sim = run_image(prefix + encode(I_ALU, 3, rA=RBX, rB=RBX) + encode(I_HALT))
        self.assertEqual(sim.REG[RBX], 0)
        self.assertEqual((sim.CC["ZF"], sim.CC["SF"], sim.CC["OF"]), (1, 0, 0))

    def test_non_alu_instructions_leave_condition_codes_unchanged(self):
        code = (
            encode(I_IRMOVQ, rA=RNONE, rB=RAX, imm=MAX)
            + encode(I_IRMOVQ, rA=RNONE, rB=RBX, imm=1)
            + encode(I_ALU, 0, rA=RAX, rB=RBX)
            + encode(I_RRMOVQ, rA=RBX, rB=RCX)
            + encode(I_NOP)
            + encode(I_HALT)
        )
        sim = run_image(code)
        self.assertEqual(sim.REG[RCX], MIN)
        self.assertEqual((sim.CC["ZF"], sim.CC["SF"], sim.CC["OF"]), (0, 1, 1))


class ConditionalTests(unittest.TestCase):
    def test_all_cmov_conditions_for_all_flag_combinations(self):
        source = 0x0123456789ABCDEF
        sentinel = 0x55AA55AA55AA55AA
        for ifun in range(7):
            for zf, sf, of in itertools.product((0, 1), repeat=3):
                with self.subTest(ifun=ifun, zf=zf, sf=sf, of=of):
                    code = bytes([
                        (I_RRMOVQ << 4) | ifun,
                        (RAX << 4) | RBX,
                        I_HALT << 4,
                    ])
                    sim = run_image(
                        code,
                        regs={RAX: source, RBX: sentinel},
                        cc={"ZF": zf, "SF": sf, "OF": of},
                    )
                    expected = source if CONDITIONS[ifun](zf, sf, of) else sentinel
                    self.assertEqual(sim.REG[RBX], expected)
                    self.assertEqual(sim.CC, {"ZF": zf, "SF": sf, "OF": of})

    def test_all_conditional_jumps_for_all_flag_combinations(self):
        target = 0x20
        for ifun in range(7):
            for zf, sf, of in itertools.product((0, 1), repeat=3):
                with self.subTest(ifun=ifun, zf=zf, sf=sf, of=of):
                    image = bytearray(0x40)
                    image[0:9] = encode(I_JMP, ifun, imm=target)
                    image[9:19] = encode(I_IRMOVQ, rA=RNONE, rB=RAX, imm=1)
                    image[19] = I_HALT << 4
                    image[target:target + 10] = encode(
                        I_IRMOVQ, rA=RNONE, rB=RAX, imm=2
                    )
                    image[target + 10] = I_HALT << 4
                    sim = run_image(
                        image,
                        cc={"ZF": zf, "SF": sf, "OF": of},
                    )
                    taken = CONDITIONS[ifun](zf, sf, of)
                    self.assertEqual(sim.REG[RAX], 2 if taken else 1)
                    self.assertEqual(sim.trace[0]["PC"], target if taken else 9)
                    self.assertEqual(sim.trace[-1]["STAT"], HLT)
                    self.assertEqual(sim.CC, {"ZF": zf, "SF": sf, "OF": of})


class StackAndExceptionTests(unittest.TestCase):
    def test_call_saves_return_address_and_ret_restores_rsp(self):
        code = bytearray(0x40)
        code[0:10] = encode(I_IRMOVQ, rA=RNONE, rB=RSP, imm=0x180)
        code[10:19] = encode(I_CALL, imm=0x30)
        code[19:29] = encode(I_IRMOVQ, rA=RNONE, rB=RAX, imm=7)
        code[29] = I_HALT << 4
        code[0x30:0x3A] = encode(I_IRMOVQ, rA=RNONE, rB=RCX, imm=5)
        code[0x3A] = I_RET << 4

        sim = run_image(code)
        self.assertEqual(sim.STAT, HLT)
        self.assertEqual(sim.PC, 0x1D)
        self.assertEqual(sim.REG[RSP], 0x180)
        self.assertEqual(sim.REG[RCX], 5)
        self.assertEqual(sim.REG[RAX], 7)
        self.assertEqual(sim.memory[0x178:0x180], struct.pack("<Q", 0x13))
        self.assertEqual(sim.trace[1]["PC"], 0x30)
        self.assertEqual(sim.trace[1]["REG"]["rsp"], 0x178)
        self.assertEqual(sim.trace[1]["MEM"][str(0x178)], 0x13)
        self.assertEqual(sim.trace[3]["PC"], 0x13)
        self.assertEqual(sim.trace[3]["REG"]["rsp"], 0x180)

    def test_push_and_pop_are_lifo_and_use_little_endian(self):
        a = 0x1111222233334444
        b = 0xAAAABBBBCCCCDDDD
        code = (
            encode(I_PUSHQ, rA=RAX)
            + encode(I_PUSHQ, rA=RBX)
            + encode(I_POPQ, rA=RCX)
            + encode(I_POPQ, rA=RDX)
            + encode(I_HALT)
        )
        sim = run_image(code, regs={RSP: 0x100, RAX: a, RBX: b})
        self.assertEqual(sim.STAT, HLT)
        self.assertEqual(sim.REG[RSP], 0x100)
        self.assertEqual(sim.REG[RCX], b)
        self.assertEqual(sim.REG[RDX], a)
        # 先压入的 a 位于较高的栈地址 0xF8，后压入的 b 位于 0xF0。
        self.assertEqual(sim.memory[0xF8:0x100], struct.pack("<Q", a))
        self.assertEqual(sim.memory[0xF0:0xF8], struct.pack("<Q", b))

    def test_push_with_underflowed_rsp_still_writes_back_decremented_rsp(self):
        code = encode(I_PUSHQ, rA=RAX) + encode(I_HALT)
        sim = run_image(code, regs={RSP: 0, RAX: 0x1234})
        self.assertEqual(len(sim.trace), 1)
        self.assertEqual((sim.PC, sim.STAT), (0, ADR))
        self.assertEqual(sim.REG[RSP], MASK - 7)
        self.assertEqual(sim.REG[RAX], 0x1234)
        self.assertEqual(sim.trace[0]["STAT"], ADR)

    def test_call_with_invalid_stack_target_is_adr_and_does_not_jump(self):
        code = encode(I_CALL, imm=0x30) + encode(I_HALT)
        sim = run_image(code, regs={RSP: 0})
        self.assertEqual(len(sim.trace), 1)
        self.assertEqual((sim.PC, sim.STAT), (0, ADR))
        self.assertEqual(sim.REG[RSP], MASK - 7)

    def test_out_of_bounds_store_sets_adr_without_changing_memory(self):
        value = 0x1122334455667788
        code = (
            encode(I_RMMOVQ, rA=RAX, rB=RBX, imm=0)
            + encode(I_HALT)
        )
        sim = run_image(code, regs={RAX: value, RBX: 8185})
        self.assertEqual(len(sim.trace), 1)
        self.assertEqual((sim.PC, sim.STAT), (0, ADR))
        self.assertEqual(sim.memory[8185:], bytes(len(sim.memory) - 8185))
        self.assertEqual(sim.REG[RAX], value)

    def test_out_of_bounds_load_returns_zero_and_still_writes_back(self):
        code = (
            encode(I_MRMOVQ, rA=RAX, rB=RBX, imm=0)
            + encode(I_HALT)
        )
        sim = run_image(code, regs={RAX: 0x123456, RBX: 0x2000})
        self.assertEqual(len(sim.trace), 1)
        self.assertEqual((sim.PC, sim.STAT), (0, ADR))
        self.assertEqual(sim.REG[RAX], 0)
        self.assertEqual(sim.REG[RBX], 0x2000)

    def test_popq_rsp_with_bad_memory_read_still_lets_valM_overwrite_valE(self):
        code = encode(I_POPQ, rA=RSP) + encode(I_HALT)
        sim = run_image(code, regs={RSP: 8192})
        self.assertEqual(len(sim.trace), 1)
        self.assertEqual((sim.PC, sim.STAT), (0, ADR))
        self.assertEqual(sim.REG[RSP], 0)  # valM=0 覆盖了递增后的 8200


if __name__ == "__main__":
    unittest.main(verbosity=2)
