"""Offline BXB2 tests. A write cut retains a byte prefix, not an analog power waveform."""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_XPSR, UC_ARM_REG_PC

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "firmware" / "src"


def compile_test(directory):
    """Compile the real main.c against the fake board, outside the source tree."""
    gcc = shutil.which("arm-none-eabi-gcc")
    if not gcc and os.environ.get("LOCALAPPDATA"):
        cube = Path(os.environ["LOCALAPPDATA"]) / "stm32cube/bundles/gnu-tools-for-stm32"
        gcc = next(iter(sorted(cube.glob("*/bin/arm-none-eabi-gcc.exe"), reverse=True)), None)
    if not gcc:
        raise SystemExit("Install Arm GNU Toolchain (arm-none-eabi-gcc) or add it to PATH.")
    gcc = Path(gcc).absolute()
    objcopy = gcc.with_name("arm-none-eabi-objcopy" + gcc.suffix)
    # The quoted include "board.h" must resolve to the test double first.
    shutil.copyfile(SRC / "main.c", directory / "main.c")
    shutil.copyfile(HERE / "board.h", directory / "board.h")
    subprocess.run([
        gcc, "-std=gnu11", "-mcpu=cortex-m3", "-mthumb", "-Os", "-ffreestanding",
        "-ffunction-sections", "-fdata-sections", "-fno-builtin", "-Wall", "-Wextra",
        "-nostdlib", "-Wl,--gc-sections", "-T", SRC / "f103.ld", "-I", SRC, "main.c",
        SRC / "boot.c", "-Wl,--start-group", "-lm", "-lc", "-lgcc", "-Wl,--end-group",
        "-o", "test.elf"
    ], cwd=directory, check=True)
    subprocess.run([objcopy, "-O", "binary", "test.elf", "test.bin"], cwd=directory, check=True)
    return (directory / "test.bin").read_bytes()


def simulate(code, mem, k1, k0, duration, skip=0, partial=0, arm=0, motion=0):
    """Reset the virtual CPU. Preserve only the last 64 KiB of simulated SPI flash."""
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    u.mem_map(0x08000000, 65536)
    u.mem_map(0x20000000, 20480)
    u.mem_map(0x30000000, 0x31000)
    stack, boot = struct.unpack_from("<II", code)
    u.mem_write(0x08000000, code)
    # Order follows the configuration enum in tests/board.h. Times in microseconds.
    cfg = (duration * 1000, k1 * 1000, k0 * 1000, 0x68, 0xEF4017,
           0, 0, 0, 0, 0, 0, 0, 0, 110000, 1042, skip, partial, 0x70,
           arm * 1000, 1800000, motion, 0, 0, 0, 8000)
    u.mem_write(0x30000000, struct.pack("<25I", *cfg))
    u.mem_write(0x30020000, mem)
    u.reg_write(UC_ARM_REG_XPSR, 1 << 24)
    u.reg_write(UC_ARM_REG_SP, stack)
    u.hook_add(UC_HOOK_MEM_WRITE, lambda cpu, *_: cpu.emu_stop(),
               begin=0x30030000, end=0x30030000)
    u.emu_start(boot, 0x0800fffc, timeout=14000000)
    regs = struct.unpack("<11I", u.mem_read(0x30000000, 44))
    until, elapsed, n, err, writes = (regs[i] for i in (0, 5, 6, 9, 10))
    assert not err and (elapsed >= until or (partial and partial == writes)), (
        err, u.reg_read(UC_ARM_REG_PC))
    lines = u.mem_read(0x30010000, n).decode("ascii").rstrip().splitlines()
    changed = bytes(u.mem_read(0x30020000, 65536))
    if not writes:
        assert changed == mem
    return changed, lines, writes


def check(lines):
    header = "BEGIN,FLASH,300,200"
    assert lines.count(header) == 1 and lines.count("END,300") == 1
    i = lines.index(header)
    assert lines[i + 301] == "END,300"
    frames = [list(map(int, row.split(",")[1:]))
              for row in lines[i + 1:i + 301] if row.startswith("F,")]
    assert len(frames) == 300 and [row[0] for row in frames] == list(range(300))
    assert all(len(row) == 6 for row in frames)
    return frames


def run(code):
    def boot(mem, **kw):
        opts = dict(k1=0, k0=4200, duration=19000, mem=mem)
        opts.update(kw)
        return simulate(code, **opts)

    def replay(mem, available):
        image, log, count = boot(mem)
        assert not count and image == mem
        status = next(s for s in log if s.startswith('S,'))
        assert status.split(',')[3:5] == ['CAL', str(available)], status
        assert not any(s.startswith(('ERR,', 'SAVE,')) for s in log)
        return check(log), [s for s in log if s.startswith('TILT,')]

    # Start with a valid manual record, then produce a distinct automatic one.
    older, log, count = boot(b'\xff' * 65536, k1=4800, k0=10000, duration=25500)
    assert count == 3024 and log.count('SAVE,OK') == 1
    old = check(log), []
    assert replay(older, 1) == old
    motion = dict(arm=3800, motion=1, k0=0, duration=15500)
    newer, log, count = boot(older, **motion)
    assert count == 3024 and log.count('SAVE,OK') == 1
    fresh = replay(newer, 2)
    assert fresh[1] == ['TILT,0'] and old[0] != fresh[0]
    assert newer[:4096] == older[:4096] and newer[8192:] == older[8192:]
    # Rebuild both original header variants from known payload data.
    legacy = bytearray(newer)
    for offset in (0, 4096):
        crc = zlib.crc32(legacy[offset+256:offset+3256])
        struct.pack_into('<4I', legacy, offset, 0x31425842, 3000, crc, crc ^ 0xffffffff)
    legacy[16:24] = b'\xff' * 8
    struct.pack_into('<I', legacy, 4112, 0x54310000)
    struct.pack_into('<I', legacy, 4116, zlib.crc32(legacy[4096:4116]))
    assert replay(bytes(legacy[:4096]) + b'\xff'*61440, 1) == old
    assert replay(bytes(legacy), 2) == fresh
    print('PASS 2 legacy header variants', flush=True)

    for offset in (0, 4, 8, 12, 16, 20, 256, 1756, 3255):
        damaged = bytearray(newer)
        damaged[4096 + offset] ^= 1
        assert replay(bytes(damaged), 1) == old, offset
    print('PASS 9 corruption cases, manual record unchanged', flush=True)

    identified = 0
    for fault in (805, 10805, 911, 10911):
        image, log, count = boot(older, skip=fault, **motion)
        assert image == older and not count and not any(s.startswith('SAVE,') for s in log)
        assert [s for s in log if s.startswith('ERR,')] == ['ERR,IMU_READ']
        reasons = [s for s in log if s.startswith('FAULT,')]
        if reasons:
            assert reasons == ['FAULT,I2C' if fault < 10000 else 'FAULT,YZ_ZERO']
            identified += 1
        i = log.index('ERR,IMU_READ')
        states = [s.split(',')[3] for s in log[:i] if s.startswith('S,')]
        assert states[-1] == ('ARMED' if fault % 10000 == 805 else 'CAPTURE')
        # A timed emulator stop can bisect the final UART line.
        # Require a full CAL/WARMUP/READY sequence before that last line.
        recovery = [s.split(',')[3] for s in log[i+1:-1] if s.startswith('S,70,EF4017,')]
        if log[-1].startswith('S,') and len(log[-1].split(','))==7:
            recovery.append(log[-1].split(',')[3])
        assert list(dict.fromkeys(recovery)) == ['CAL', 'WARMUP', 'READY']
        assert recovery[-1] == 'READY'
    print('PASS 4 one-shot fault cases, no incomplete writes', flush=True)

    cuts = [1, 256, 257, 2999, *range(3000, 3024)]
    for cut in cuts:
        image, log, count = boot(older, partial=cut, **motion)
        assert count == cut and 'SAVE,OK' not in log
        assert image[:4096] == older[:4096] and image[8192:] == older[8192:]
        # At 3016 bytes, a header prefix must not be accepted as a legacy record.
        assert replay(image, 1) == old, cut
    print(f'PASS {len(cuts)} interrupted writes, previous record recovered', flush=True)
    image, log, count = boot(older, partial=3024, **motion)
    assert count == 3024 and image == newer and replay(image, 2) == fresh
    print('PASS full 3024-byte record recognized after restart', flush=True)
    assert identified == 4 and len(cuts) == 28
    print("PASS 44/44 simulated recovery cases")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O so that all test assertions are active")
    with tempfile.TemporaryDirectory(prefix="roll_recovery_") as folder:
        run(compile_test(Path(folder).resolve()))
