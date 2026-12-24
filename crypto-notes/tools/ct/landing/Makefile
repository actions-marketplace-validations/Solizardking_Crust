OUT ?= ../build
PADS = $(if $(findstring aarch64,$(shell $(CC) -dumpmachine)),-mbranch-protection=standard,-fcf-protection)
all: $(OUT)/land $(OUT)/land.so $(OUT)/land_program $(OUT)/land_plants.so
$(OUT)/land: land.c ../load.h ../ct.h
	@mkdir -p $(OUT)
	$(CC) -O2 -Wall -Wextra -rdynamic -Wl,-z,now -o $@ $< -ldl
$(OUT)/land.so: land.c ../load.h ../ct.h
	@mkdir -p $(OUT)
	$(CC) -O2 -DPRELOAD -Wno-unused-function -shared -fPIC -Wl,-z,now -o $@ $<
$(OUT)/land_program: plants.c $(OUT)/land_plants.o ../ct.h
	$(CC) -O1 -DPROGRAM $(PADS) -o $@ $< $(OUT)/land_plants.o
$(OUT)/land_plants.o: plants.S
	@mkdir -p $(OUT)
	$(CC) -c -o $@ $<
$(OUT)/land_plants.so: plants.c $(OUT)/land_plants.o ../ct.h
	$(CC) -O2 -Wall -Wextra $(PADS) -shared -fPIC -Wl,-z,now,-Bsymbolic -o $@ $< $(OUT)/land_plants.o
