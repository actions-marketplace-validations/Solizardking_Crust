# make: the program that writes tables, and the tests, in ../build
include flags.mk
OUT ?= ../build
all: $(OUT)/x86step-table $(OUT)/x86step-count $(OUT)/x86step-forms
$(OUT)/x86step-table: src/main.rs Cargo.toml Cargo.lock
	cargo build -q --locked --release --target-dir $(OUT)/target && cp $(OUT)/target/release/x86step-table $@
$(OUT)/x86step-count: count.c step.h kernel.h ../armstep/base.h
	mkdir -p $(OUT) && $(CC) $(STEP) -o $@ $<
$(OUT)/x86step-forms: forms.c
	mkdir -p $(OUT) && $(CC) -O1 -fno-builtin -static -no-pie -o $@ $<
