# make: the program that marks secrets and its planted leaks, in ../build; the headers are those of the valgrind on PATH
OUT ?= ../build
all: $(OUT)/taint $(OUT)/valgrind-leaks.so
	$(MAKE) -s -C .. OUT=$(abspath $(OUT))
$(OUT)/taint: taint.c ../ct.h ../load.h
	mkdir -p $(OUT) && $(CC) -O2 -g -Wall -Wextra -rdynamic -Wl,-z,now -I.. -I$(dir $(shell command -v valgrind))../include -o $@ $< -ldl
$(OUT)/valgrind-leaks.so: leaks.c ../ct.h $(wildcard *.leaks)
	mkdir -p $(OUT)/valgrind-leaks && cat /dev/null $(wildcard *.leaks) > $(OUT)/valgrind-leaks/more.h
	$(CC) -O2 -g -shared -fPIC -I.. -I$(OUT)/valgrind-leaks -o $@ $<
.PHONY: all
