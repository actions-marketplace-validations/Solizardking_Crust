# make: the tool and its planted leaks, in ../build
OUT ?= ../build
all: $(OUT)/steptaint $(OUT)/leaks.so
	$(MAKE) -s -C .. OUT=$(abspath $(OUT))
$(OUT)/steptaint: $(wildcard src/*) build.rs Cargo.toml Cargo.lock
	cargo build -q --locked --release --target-dir $(OUT)/target && cp $(OUT)/target/release/steptaint $@
$(OUT)/leaks.so: leaks.c ../ct.h
	mkdir -p $(OUT) && $(CC) -O2 -g -shared -fPIC -I.. -Wl,-z,now -o $@ $<
.PHONY: all
