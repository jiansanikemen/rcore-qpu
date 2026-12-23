IVERILOG ?= iverilog
VVP ?= vvp
VERILATOR ?= verilator
VECTORS ?= vectors.txt

.PHONY: test test-iverilog test-verilator test-axi-iverilog test-axi-verilator lint
test: test-iverilog test-verilator test-axi-iverilog test-axi-verilator

test-iverilog: build/tb_qpu_regs.vvp
	$(VVP) $< "+vectors=$(VECTORS)" +wave=build/iverilog.vcd

test-verilator: build/obj_dir/Vqpu_regs
	$< "$(VECTORS)" build/verilator.vcd

test-axi-iverilog: build/tb_qpu_axi_lite.vvp
	$(VVP) $< "+vectors=$(VECTORS)" +wave=build/axi-iverilog.vcd

test-axi-verilator: build/obj_axi/Vtb_qpu_axi_lite
	$< "+vectors=$(VECTORS)" +wave=build/axi-verilator.vcd

build/tb_qpu_axi_lite.vvp: qpu_regs.sv qpu_axi_lite.sv tb_qpu_axi_lite.sv Makefile | build
	$(IVERILOG) -g2012 -Wall -s tb_qpu_axi_lite -o $@ qpu_regs.sv qpu_axi_lite.sv tb_qpu_axi_lite.sv

build/obj_axi/Vtb_qpu_axi_lite: qpu_regs.sv qpu_axi_lite.sv tb_qpu_axi_lite.sv Makefile | build
	$(VERILATOR) --binary --timing -j 1 -Wall --trace --top-module tb_qpu_axi_lite \
	    --Mdir build/obj_axi qpu_regs.sv qpu_axi_lite.sv tb_qpu_axi_lite.sv

lint:
	$(VERILATOR) --lint-only -Wall --top-module qpu_axi_lite qpu_regs.sv qpu_axi_lite.sv

build/tb_qpu_regs.vvp: qpu_regs.sv tb_qpu_regs.sv Makefile | build
	$(IVERILOG) -g2012 -Wall -s tb_qpu_regs -o $@ qpu_regs.sv tb_qpu_regs.sv

build/obj_dir/Vqpu_regs: qpu_regs.sv verilator_qpu.cpp Makefile | build
	$(VERILATOR) --cc --exe --build -j 1 -Wall --trace --top-module qpu_regs \
	    --Mdir build/obj_dir qpu_regs.sv "$(CURDIR)/verilator_qpu.cpp"

build:
	mkdir -p $@
