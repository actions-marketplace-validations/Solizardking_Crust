# make: the sampler and its controls, in build/
OUT ?= build
$(if $(filter 1,$(words $(OUT))),,$(error OUT must be one word))
all: $(OUT)/sample $(OUT)/0/controls.so
$(OUT)/sample: sample.c ct.h load.h train.h
	mkdir -p $(OUT) && $(CC) -O2 -Wall -Wextra -rdynamic -o $@ $< -ldl -lm
$(OUT)/0/controls.so: controls.c ct.h link.sh
	CC="$(CC)" bash link.sh $(OUT) controls -Wall -Wextra $<
clean:
	rm -rf "$(OUT)/sample" "$(OUT)"/[0-7]/controls.so "$(OUT)/controls.o"
.PHONY: all clean
