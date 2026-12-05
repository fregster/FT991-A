"""WS10 D10.10: cycles of the stock APF FIR run routine 0x11814970, measured in the
C674x interpreter (tests/c674x_emu.py) on concrete random data.

Lab notebook script (analysis/ is outside the quality gates). It reads the pinned DSP
image given on the command line, disassembles 0x11814880-0x11814A1F into memory with
GNU objdump and runs it; nothing derived from the firmware is written anywhere.

    python -I analysis/perf/scripts/apf_fir_cost.py <AH067_V0112.dat> <tic6x-elf-objdump>

Four model extensions are local to this script (tests/c674x_emu.py refuses these forms):

1. SPLOOPD (SPRUFE8B 7.9.3): ILC is loaded with the SPLOOPD; for ii >= 4 the loop runs
   ILC + 1 iterations.
2. A protected load inside the SPLOOP body (the first loop sits in a PROT fetch packet):
   the load and then 4 NOP cycles (SPRUFE8B table 3-14).
3. Post-loop code that starts inside the epilog, when it is a lone BNOP whose NOP cycles
   cover the rest of the epilog (the first loop's exit).
4. No cross-path stall, and no loop-buffer refusal, when the register read over the
   cross path was written by a load (SPRUFE8B 7.15.2: "No stall is required or inserted
   when the register being read has data placed by a load instruction").

The signed remainder 0x118168E0 (called once per FIR call) uses SUBC, NORM and stacked
branches, which the interpreter does not model. It is replaced by a stub that computes
the remainder and charges REM_CYCLES, counted by hand from the listing for the case the
FIR hits (operand bit lengths within 6 of each other): five packets issue the stacked
branches (cycles 0-5), the SUBC packet runs five times as they land (cycles 6-10), and
the return issued at cycle 11 lands at cycle 16. So the target issues 16 cycles after
entry; 1-2 more when (idx + 1) is far shorter than N (idx + 1 <= 4 for N = 291). The
CALLP's own 6 cycles are counted by the interpreter.
"""

import dataclasses
import random
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
sys.path[:0] = [str(REPO / "src"), str(REPO / "tests")]

import c674x_emu as emu  # noqa: E402
from ft991a.dsp_fw import DspFirmware  # noqa: E402

RUN, REM, RETURN = 0x11814970, 0x118168E0, 0x0BAD0000
REM_CYCLES = 16
DESC, LINE, TABLE = 0x11900000, 0x11901000, 0x11902000  # scratch addresses for the model


class Machine(emu.Machine):
    """tests/c674x_emu.py plus the four extensions in the module docstring."""

    sploopd: set[int] = set()

    def schedule(self, insn, target, value, delay):  # noqa: ANN001, ANN201, D102
        if insn.op.startswith("ld"):
            self.__dict__.setdefault("loaded", set()).add((target, self.cycle + 1 + delay))
        super().schedule(insn, target, value, delay)

    def cross_check(self, insn, *, in_buffer):  # noqa: ANN001, ANN201, D102
        if insn.cross:
            other = "b" if insn.side == "a" else "a"
            fresh = [
                r for t in insn.operands for r in re.findall(r"\b([ab]\d+)\b", t)
                if r.startswith(other) and self.landed_at.get(r) == self.cycle
            ]  # fmt: skip
            if fresh and all((r, self.cycle) in self.__dict__.get("loaded", ()) for r in fresh):
                return
        super().cross_check(insn, in_buffer=in_buffer)

    def sploop(self, packet):  # noqa: ANN001, ANN201, D102
        if packet.address in self.sploopd:
            (write,) = [w for w in self.pending if w.target == "ilc"]
            self.pending.remove(write)
            self.ilc, self.ilc_written = int(write.value) + 1, self.cycle - emu.ILC_LATENCY
        ii, address, dynlen = int(packet.insns[0].operands[0]), packet.next_address, 0
        while True:
            part = self.packets[address]
            dynlen += part.cycles
            kernel = next((i for i in part.insns if i.op == "spkernel"), None)
            if kernel is not None:
                break
            address = part.next_address
        fstg, fcyc = (int(v) for v in kernel.operands)
        delay = fstg * ii + fcyc
        if delay >= dynlen - ii:
            return super().sploop(packet)
        post = self.packets[part.next_address]
        assert [i.op for i in post.insns] == ["bnop"], post  # noqa: S101
        assert delay + post.cycles >= dynlen - ii, post  # noqa: S101
        late = dataclasses.replace(kernel, operands=("0", str(dynlen - ii)))
        self.packets[address] = dataclasses.replace(
            part, insns=tuple(late if i is kernel else i for i in part.insns)
        )
        try:
            following = super().sploop(packet)
        finally:
            self.packets[address] = part
        self.cycle -= dynlen - ii - delay
        return following


def packets(text: str) -> dict[int, emu.Packet]:
    out = {}
    for address, packet in emu.parse_listing(text).items():
        insns = packet.insns
        if insns[0].op == "sploopd":
            Machine.sploopd.add(address)
            insns = (dataclasses.replace(insns[0], op="sploop"), *insns[1:])
        if any(i.prot for i in insns):
            protected_load = any(i.op.startswith("ld") for i in insns)
            insns = tuple(dataclasses.replace(i, prot=False) for i in insns)
            if protected_load:
                insns = (*insns, emu.Insn(address, True, None, "nop", "", ("5",), False, "nop 5"))
        out[address] = dataclasses.replace(packet, insns=insns)
    return out


def listing(image: Path, objdump: str) -> str:
    code = DspFirmware.from_bytes(image.read_bytes()).read(0x11814880, 0x1A0)
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "code.bin"
        path.write_bytes(code)
        command = [objdump, "-D", "-b", "binary", "-m", "tic6x", "-EL",
                   "--adjust-vma=0x11814880", str(path)]  # fmt: skip
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout  # noqa: S603


def bits(x: float) -> int:
    return struct.unpack("<I", struct.pack("<f", x))[0]


def run_fir(code, taps: int, index: int, rng: random.Random, *, drain: bool = False):  # noqa: ANN001, ANN201
    """One call of 0x11814970: (cycles, result equals the plain float sum, index right)."""
    memory = {DESC: LINE, DESC + 4: TABLE, DESC + 8: taps, DESC + 12: index}
    for k in range(taps):
        memory[LINE + 4 * k] = bits(rng.uniform(-1, 1))
        memory[TABLE + 4 * k] = bits(rng.uniform(-1, 1))
    x = bits(rng.uniform(-1, 1))
    pool = emu.Pool(concrete=True)
    regs = dict.fromkeys(emu.REGISTERS, 0)
    regs.update(a4=DESC, b4=x, b3=RETURN, b15=0x11835000)
    machine = Machine(
        code, pool, regs, memory=memory.__getitem__,
        writable=lambda a: DESC <= a < DESC + 16 or LINE <= a < LINE + 4 * taps, drain=drain,
    )  # fmt: skip
    machine.call(RUN, REM)
    machine.regs["a4"] = machine.concrete("a4") % machine.concrete("b4")  # both positive here
    machine.cycle += REM_CYCLES
    cycles = machine.call(machine.concrete("b3"), RETURN)
    line = [memory[LINE + 4 * k] for k in range(taps)]
    line[index] = x
    start, acc = (index + 1) % taps, 0
    for k in range(taps):
        product = emu._FLOAT_OPS["mpysp"](line[(start + k) % taps], memory[TABLE + 4 * k])  # noqa: SLF001
        acc = emu._FLOAT_OPS["addsp"](acc, product)  # noqa: SLF001
    return cycles, machine.regs["a4"] == acc, machine.stores.get(DESC + 12) == start


def main() -> None:
    code = packets(listing(Path(sys.argv[1]), sys.argv[2]))
    rng = random.Random(1)  # noqa: S311 - reproducible test data
    for taps in (291, 189, 101, 91):
        runs = [run_fir(code, taps, i, rng) for i in (0, 1, taps // 2, taps - 2, taps - 1)]
        print(taps, sorted({c for c, _, _ in runs}), all(ok and idx for _, ok, idx in runs))  # noqa: T201


if __name__ == "__main__":
    main()
