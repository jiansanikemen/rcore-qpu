IVERILOG ?= iverilog
VVP ?= vvp
VERILATOR ?= verilator
VECTORS ?= vectors.txt

.PHONY: test test-iverilog test-verilator lint
test: test-iverilog test-verilator

test-iverilog: build/tb_qpu_regs.vvp
	$(VVP) $< "+vectors=$(VECTORS)" +wave=build/iverilog.vcd

test-verilator: build/obj_dir/Vqpu_regs
	$< "$(VECTORS)" build/verilator.vcd

lint:
	$(VERILATOR) --lint-only -Wall --top-module qpu_regs qpu_regs.sv

build/tb_qpu_regs.vvp: qpu_regs.sv tb_qpu_regs.sv Makefile | build
	$(IVERILOG) -g2012 -Wall -s tb_qpu_regs -o $@ qpu_regs.sv tb_qpu_regs.sv

build/obj_dir/Vqpu_regs: qpu_regs.sv verilator_qpu.cpp Makefile | build
	$(VERILATOR) --cc --exe --build -j 1 -Wall --trace --top-module qpu_regs \
	    --Mdir build/obj_dir qpu_regs.sv "$(CURDIR)/verilator_qpu.cpp"

build:
	mkdir -p $@
