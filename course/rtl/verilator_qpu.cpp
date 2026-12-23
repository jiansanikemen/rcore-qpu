#include "Vqpu_regs.h"
#include "verilated.h"
#include "verilated_vcd_c.h"

#include <cstdint>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>

static std::uint32_t hex_word(const std::string &word) {
    if (word.empty() || word.size() > 8 ||
        word.find_first_not_of("0123456789abcdefABCDEF") != std::string::npos) {
        throw std::runtime_error("expected a 32-bit hexadecimal operand");
    }
    return static_cast<std::uint32_t>(std::stoul(word, nullptr, 16));
}

static void expect(const char *quantity, std::uint32_t actual, std::uint32_t expected) {
    if (actual != expected) {
        std::ostringstream message;
        message << quantity << " expected 0x" << std::hex << expected << ", got 0x" << actual;
        throw std::runtime_error(message.str());
    }
}

static void clock_edge(Vqpu_regs &dut, VerilatedContext &ctx, VerilatedVcdC &wave) {
    ctx.timeInc(5);
    dut.clk_i = 1;
    dut.eval();
    wave.dump(ctx.time());
    ctx.timeInc(5);
    dut.clk_i = 0;
    dut.eval();
    wave.dump(ctx.time());
}

int main(int argc, char **argv) {
    if (argc != 3) {
        std::cerr << "usage: " << argv[0] << " VECTORS WAVE.vcd\n";
        return 2;
    }
    std::ifstream vectors(argv[1]);
    if (!vectors) {
        std::cerr << "cannot open " << argv[1] << '\n';
        return 2;
    }

    VerilatedContext ctx;
    ctx.traceEverOn(true);
    Vqpu_regs dut{&ctx};
    VerilatedVcdC wave;
    dut.trace(&wave, 2);
    wave.open(argv[2]);
    if (!wave.isOpen()) {
        std::cerr << "cannot open " << argv[2] << '\n';
        return 2;
    }
    dut.clk_i = 0;
    dut.rst_i = 0;
    dut.tick_i = 0;
    dut.wr_i = 0;
    dut.wstrb_i = 0xf;
    dut.addr_i = 0;
    dut.wdata_i = 0;
    dut.eval();
    wave.dump(ctx.time());

    unsigned line_number = 0;
    unsigned commands = 0;
    unsigned checks = 0;
    try {
        std::string line;
        while (std::getline(vectors, line)) {
            ++line_number;
            std::istringstream record(line);
            std::string op, first, second, extra;
            if (!(record >> op) || op.front() == '#') {
                continue;
            }
            if (!(record >> first >> second) || (record >> extra)) {
                throw std::runtime_error("expected operation and two operands");
            }
            const auto a = hex_word(first);
            const auto b = hex_word(second);
            ++commands;
            if (op == "P" && a == 0 && b == 0) {
                dut.rst_i = 1;
                clock_edge(dut, ctx, wave);
                dut.rst_i = 0;
            } else if (op == "W") {
                dut.addr_i = a;
                dut.wdata_i = b;
                dut.wr_i = 1;
                clock_edge(dut, ctx, wave);
                dut.wr_i = 0;
            } else if (op == "T" && a == 0) {
                dut.tick_i = 1;
                for (std::uint32_t i = 0; i < b; ++i) {
                    clock_edge(dut, ctx, wave);
                }
                dut.tick_i = 0;
            } else if (op == "R") {
                dut.addr_i = a;
                dut.eval();
                expect("register", dut.rdata_o, b);
                ++checks;
            } else if (op == "I" && a == 0 && b <= 1) {
                dut.eval();
                expect("IRQ", dut.irq_o, b);
                ++checks;
            } else {
                throw std::runtime_error("unknown operation or invalid operands");
            }
            ctx.timeInc(1);
            dut.eval();
            wave.dump(ctx.time());
        }
        if (!vectors.eof()) {
            throw std::runtime_error("error reading vectors");
        }
        if (checks == 0) {
            throw std::runtime_error("no vector checks");
        }
    } catch (const std::exception &error) {
        std::cerr << argv[1] << ':' << line_number << ": " << error.what() << '\n';
        return 1;
    }
    dut.final();
    wave.close();
    std::cout << "PASS Verilator RTL vectors: " << commands << " operations, " << checks << " checks\n";
}
