# STEP: how a tool on step.h is compiled; it uses no library and no vector register, and lies at 1.5 GiB
STEP = -O2 -g -Wall -static -nostdlib -ffreestanding -fno-pie -no-pie -fno-stack-protector -mgeneral-regs-only -mno-red-zone -fcf-protection=none -Wl,-Ttext-segment=0x60000000 \
	$(if $(findstring clang,$(shell $(CC) --version)),,-fno-tree-loop-distribute-patterns)
