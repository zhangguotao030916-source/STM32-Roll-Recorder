"""Build only. No communication with any physical hardware."""
import os,subprocess as sp,shutil
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
Path('build').mkdir(exist_ok=True)
gcc=shutil.which('arm-none-eabi-gcc')
if not gcc:
    dirs=Path(os.environ.get('LOCALAPPDATA','.'))/'stm32cube/bundles/gnu-tools-for-stm32'
    gcc=next(iter(sorted(dirs.glob('*/bin/arm-none-eabi-gcc.exe'),reverse=True)),None)
if not gcc: raise SystemExit('Install Arm GNU Toolchain (arm-none-eabi-gcc) or add it to PATH.')
def cmd(tool,*args):
    path=Path(gcc).parent/('arm-none-eabi-'+tool+Path(gcc).suffix)
    sp.run([str(path),*args],check=True)
elf='build/blackbox.elf'
cmd('gcc','-std=gnu11','-mcpu=cortex-m3','-mthumb','-Os','-ffreestanding',
    '-ffunction-sections','-fdata-sections','-fno-builtin','-Wall','-Wextra','-Werror',
    '-nostdlib','-Wl,--gc-sections','-Tsrc/f103.ld',
    'src/main.c','src/boot.c','-lm','-lc','-lgcc','-o',elf)
cmd('objcopy','-O','ihex',elf,'build/blackbox.hex')
cmd('objcopy','-O','binary',elf,'build/blackbox.bin')
cmd('size',elf)
