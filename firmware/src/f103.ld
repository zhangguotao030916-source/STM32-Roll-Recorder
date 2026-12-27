ENTRY(reset)
MEMORY
{
  flash (rx) : ORIGIN = 0x08000000, LENGTH = 64K
  ram (rwx) : ORIGIN = 0x20000000, LENGTH = 20K
}
_stack = ORIGIN(ram) + LENGTH(ram);
SECTIONS
{
  .vectors : { KEEP(*(.vectors)) } > flash
  .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > flash
  .ARM.exidx : { *(.ARM.exidx*) } > flash
  .data : { _data = .; *(.data*) . = ALIGN(4); _data_end = .; } > ram AT>flash
  _initdata = LOADADDR(.data);
  .bss (NOLOAD) : { _bss = .; *(.bss*) *(COMMON) . = ALIGN(4); _bss_end = .; } > ram
  ASSERT(_bss_end + 1024 < _stack, "Not enough stack space")
}
