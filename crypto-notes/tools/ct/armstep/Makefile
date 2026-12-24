# CC: a compiler for AArch64
include flags.mk
OUT ?= ../build
$(OUT)/armstep_tries: tries.c $(wildcard *.h)
	@mkdir -p $(OUT)
	$(CC) $(STEP) -o $@ $<
