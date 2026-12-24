# CC: a compiler for AArch64
include ../armstep/flags.mk
OUT ?= ../build
all: $(OUT)/armtaint
tests: all $(OUT)/armtaint_leaks $(OUT)/armtaint_trials
$(OUT)/armtaint: taint.c follow.h $(wildcard ../armstep/*.h)
	@mkdir -p $(OUT)
	$(CC) $(STEP) -o $@ $<
$(OUT)/armtaint_leaks: main.c leaks.c ../load.h ../ct.h
	@mkdir -p $(OUT)
	$(CC) -O2 -g -Wall -static -o $@ main.c leaks.c
$(OUT)/armtaint_trials: main.c trials.py rules.py ../load.h ../ct.h
	CC=$(CC) python3 trials.py > $@.c
	$(CC) -O2 -Wall -static -I. -o $@ main.c $@.c
