OUT ?= ../build
all: $(OUT)/scan $(OUT)/scan_plants.so
$(OUT)/scan: scan.c call.h ../load.h ../ct.h
	@mkdir -p $(OUT)
	$(CC) -O2 -Wall -Wextra -fno-builtin-malloc -rdynamic -Wl,-z,now -o $@ $< -ldl
$(OUT)/scan_plants.so: plants.c ../ct.h
	@mkdir -p $(OUT)
	$(CC) -O1 -Wall -Wextra -fno-stack-protector -shared -fPIC -Wl,-z,now -o $@ $<
