`timescale 1ns/1ps
`default_nettype none
module tb_qpu_regs;
    reg clk = 0;
    reg rst = 0, tick = 0, wr = 0;
    reg [31:0] addr = 0, wdata = 0;
    reg [3:0] wstrb = 4'hf;
    wire [31:0] rdata;
    wire irq;
    int checks = 0;

    qpu_regs dut (
        .clk_i(clk), .rst_i(rst), .tick_i(tick), .addr_i(addr),
        .wr_i(wr), .wstrb_i(wstrb), .wdata_i(wdata), .rdata_o(rdata), .irq_o(irq)
    );

    task automatic clock_edge;
        #5 clk = 1;
        #5 clk = 0;
    endtask

    task automatic step(input int unsigned count);
        tick = 1;
        repeat (count) clock_edge();
        tick = 0;
    endtask

    task automatic write_reg(
        input logic [31:0] offset, value,
        input logic [3:0] strobes = 4'hf,
        input logic with_tick = 0
    );
        addr = offset;
        wdata = value;
        wstrb = strobes;
        wr = 1;
        tick = with_tick;
        clock_edge();
        tick = 0;
        wr = 0;
        wstrb = 4'hf;
    endtask

    task automatic check_reg(input logic [31:0] offset, expected);
        addr = offset;
        #1;
        if (rdata !== expected)
            $fatal(1, "offset %08h expected %08h, got %08h", offset, expected, rdata);
        checks++;
    endtask

    task automatic check_irq(input logic expected);
        #1;
        if (irq !== expected)
            $fatal(1, "IRQ expected %b, got %b", expected, irq);
        checks++;
    endtask

    task automatic platform_reset;
        rst = 1;
        clock_edge();
        rst = 0;
    endtask

    task run_vectors(input reg [4095:0] path);
        int fd, fields, line_number, commands, start_checks;
        reg [2047:0] line;
        reg [2047:0] op, extra;
        string operation;
        logic [31:0] a, b;
        fd = $fopen(path, "r");
        if (fd == 0) $fatal(1, "cannot open %0s", path);
        line_number = 0;
        commands = 0;
        start_checks = checks;
        while ($fgets(line, fd) != 0) begin
            line_number++;
            fields = $sscanf(line, "%s %h %h %s", op, a, b, extra);
            operation = $sformatf("%0s", op);
            if (fields > 0 && operation.substr(0, 0) != "#") begin
                if (fields != 3)
                    $fatal(1, "%0s:%0d expected operation and two operands", path, line_number);
                commands++;
                case (op)
                    "P": begin
                        if (a != 0 || b != 0) $fatal(1, "%0s:%0d invalid reset", path, line_number);
                        platform_reset();
                    end
                    "W": write_reg(a, b);
                    "R": begin
                        addr = a;
                        #1;
                        if (rdata !== b)
                            $fatal(1, "%0s:%0d read %08h expected %08h, got %08h",
                                   path, line_number, a, b, rdata);
                        checks++;
                    end
                    "T": begin
                        if (a != 0) $fatal(1, "%0s:%0d invalid tick operand", path, line_number);
                        step(b);
                    end
                    "I": begin
                        #1;
                        if (a != 0 || b > 1 || irq !== b[0])
                            $fatal(1, "%0s:%0d IRQ expected %0d, got %b", path, line_number, b, irq);
                        checks++;
                    end
                    default: $fatal(1, "%0s:%0d unknown operation %s", path, line_number, op);
                endcase
            end
        end
        $fclose(fd);
        if (checks == start_checks) $fatal(1, "no vector checks in %0s", path);
        $display("PASS vectors: %0d operations, %0d checks", commands, checks - start_checks);
    endtask

    task automatic check_clock_edges;
        int start_checks;
        start_checks = checks;
        platform_reset();
        write_reg('h24, 1);
        write_reg('h0c, 'h48);
        write_reg('h14, 'h41);
        write_reg('h10, 2);
        write_reg('h08, 1, 4'hf, 1); // START and tick, pre-edge IDLE.
        repeat (3) clock_edge();    // Never count a clock with tick low.
        check_reg('h04, 1);
        check_reg('h28, 0);

        // Partial RESET is bad access and leaves the job executing.
        write_reg('h08, 4, 4'h1, 1);
        check_reg('h20, 5);
        check_reg('h04, 1);
        check_reg('h28, 1);
        check_irq(0);

        // Simultaneous ACK and completion sees pre-edge BUSY.
        write_reg('h08, 2, 4'hf, 1);
        check_reg('h04, 2);
        check_reg('h18, 9);
        check_reg('h20, 2);
        check_reg('h28, 2);
        check_reg('h1c, 1);
        check_irq(1);
        write_reg('h08, 2);
        check_reg('h04, 0);
        check_reg('h20, 0);
        check_irq(0);

        // RESET wins on the would-be completion edge.
        write_reg('h10, 1);
        write_reg('h08, 1);
        write_reg('h08, 4, 4'hf, 1);
        check_reg('h04, 0);
        check_reg('h28, 2);
        check_reg('h18, 0);
        check_reg('h1c, 0);
        check_reg('h24, 1);
        check_irq(0);

        // Platform reset wins over both tick and an IRQ_ENABLE write.
        write_reg('h10, 1);
        write_reg('h08, 1);
        rst = 1;
        write_reg('h24, 1, 4'hf, 1);
        rst = 0;
        check_reg('h04, 0);
        check_reg('h28, 0);
        check_reg('h10, 0);
        check_reg('h24, 0);
        check_irq(0);
        $display("PASS clock edges and write strobes: %0d checks", checks - start_checks);
    endtask

    task automatic check_counter_rollover;
        int start_checks;
        start_checks = checks;
        platform_reset();
        write_reg('h10, 2);
        write_reg('h08, 1);

        // Preload only in simulation to reach the boundary in two ticks.
        force dut.busy_cycles = 64'hfffffffe_ffffffff;
        release dut.busy_cycles;
        check_reg('h2c, 'hfffffffe);
        check_reg('h28, 'hffffffff);
        step(1);
        check_reg('h28, 0);
        check_reg('h2c, 'hffffffff);
        check_reg('h04, 1);

        force dut.busy_cycles = 64'hffffffff_ffffffff;
        release dut.busy_cycles;
        step(1);
        check_reg('h28, 0);
        check_reg('h2c, 0);
        check_reg('h04, 2);
        $display("PASS counter carry and wrap: %0d checks", checks - start_checks);
    endtask

    initial begin
        reg [4095:0] vectors, wave;
        if (!$value$plusargs("vectors=%s", vectors)) vectors = "vectors.txt";
        if ($value$plusargs("wave=%s", wave)) begin
            $dumpfile(wave);
            $dumpvars(0, dut);
        end
        run_vectors(vectors);
        check_clock_edges();
        check_counter_rollover();
        $display("PASS Icarus RTL: %0d checks", checks);
        $finish;
    end
endmodule
`default_nettype wire
