`timescale 1ns/1ps
`default_nettype none

module tb_qpu_axi_lite;
    reg clk = 0, resetn = 0, tick = 0;
    reg [31:0] awaddr = 0, wdata = 0, araddr = 0;
    reg [3:0] wstrb = 0;
    reg awvalid = 0, wvalid = 0, bready = 0, arvalid = 0, rready = 0;
    wire awready, wready, bvalid, arready, rvalid, irq;
    wire [1:0] bresp, rresp;
    wire [31:0] rdata;
    localparam [1:0] OKAY = 0, SLVERR = 2;
    int checks = 0;

    qpu_axi_lite dut (
        .aclk(clk), .aresetn(resetn), .tick_i(tick),
        .s_axi_awaddr(awaddr), .s_axi_awprot(3'b0),
        .s_axi_awvalid(awvalid), .s_axi_awready(awready),
        .s_axi_wdata(wdata), .s_axi_wstrb(wstrb),
        .s_axi_wvalid(wvalid), .s_axi_wready(wready),
        .s_axi_bresp(bresp), .s_axi_bvalid(bvalid), .s_axi_bready(bready),
        .s_axi_araddr(araddr), .s_axi_arprot(3'b0),
        .s_axi_arvalid(arvalid), .s_axi_arready(arready),
        .s_axi_rdata(rdata), .s_axi_rresp(rresp),
        .s_axi_rvalid(rvalid), .s_axi_rready(rready), .irq_o(irq)
    );

    task automatic edge_cycle;
        #5 clk = 1;
        #5 clk = 0;
    endtask

    task automatic require(input logic condition, input string description);
        if (condition !== 1'b1) $fatal(1, "%s at %0t", description, $time);
        checks++;
    endtask

    task automatic platform_reset;
        resetn = 0;
        edge_cycle();
        require({awready, wready, arready, bvalid, rvalid, irq} === 6'b0,
                "platform reset clears pending responses and IRQ");
        resetn = 1;
        edge_cycle();
    endtask

    task automatic step(input int unsigned count);
        tick = 1;
        repeat (count) edge_cycle();
        tick = 0;
    endtask

    task automatic take_write_response(input logic [1:0] expected);
        require(bvalid && bresp === expected, $sformatf("BRESP expected %b, got %b", expected, bresp));
        bready = 1;
        edge_cycle();
        bready = 0;
        require(!bvalid, "accepted B response retires once");
    endtask

    task automatic write_reg(input logic [31:0] offset, value,
                             input logic [3:0] strobes = 4'hf,
                             input logic [1:0] response = OKAY);
        awaddr = offset;
        wdata = value;
        wstrb = strobes;
        awvalid = 1;
        wvalid = 1;
        #1;
        require(awready && wready && !bvalid, "AW and W both ready");
        edge_cycle();
        awvalid = 0;
        wvalid = 0;
        require(!bvalid, "B waits for register commit");
        edge_cycle();
        take_write_response(response);
    endtask

    task automatic accept_read(input logic [31:0] offset);
        araddr = offset;
        arvalid = 1;
        #1;
        require(arready, "AR ready");
        edge_cycle();
        arvalid = 0;
    endtask

    task automatic check_read_response(input logic [31:0] expected);
        require(rvalid && rresp === OKAY && rdata === expected,
                $sformatf("R expected %08h, got %08h (valid %b, resp %b)",
                          expected, rdata, rvalid, rresp));
    endtask

    task automatic take_read_response(input logic [31:0] expected);
        check_read_response(expected);
        rready = 1;
        edge_cycle();
        rready = 0;
        require(!rvalid, "accepted R response retires once");
    endtask

    task automatic check_reg(input logic [31:0] offset, expected);
        accept_read(offset);
        take_read_response(expected);
    endtask

    task automatic run_vectors(input reg [4095:0] path);
        int fd, fields, commands, line_number;
        reg [2047:0] line, op;
        string text_line, operation;
        logic [31:0] a, b;
        fd = $fopen(path, "r");
        if (fd == 0) $fatal(1, "cannot open %0s", path);
        commands = 0;
        line_number = 0;
        while ($fgets(line, fd) != 0) begin
            line_number++;
            // Convert the packed fgets buffer before scanning its text.
            text_line = $sformatf("%0s", line);
            fields = $sscanf(text_line, "%s %h %h", op, a, b);
            operation = $sformatf("%0s", op);
            if (fields > 0 && operation.substr(0, 0) != "#") begin
                if (fields != 3) $fatal(1, "%0s:%0d malformed vector", path, line_number);
                commands++;
                case (op)
                    "P": platform_reset();
                    "W": write_reg(a, b, 4'hf, (a[1:0] != 0 || a > 'h2c) ? SLVERR : OKAY);
                    "R": check_reg(a, b);
                    "T": step(b);
                    "I": require(irq === b[0], $sformatf("%0s:%0d IRQ", path, line_number));
                    default: $fatal(1, "%0s:%0d unknown operation %s", path, line_number, op);
                endcase
            end
        end
        $fclose(fd);
        if (commands == 0) $fatal(1, "no vectors in %0s", path);
        $display("PASS AXI shared protocol vectors: %0d operations, %0d checks", commands, checks);
    endtask

    task automatic check_split_writes;
        awaddr = 'h0c;
        awvalid = 1;
        #1;
        require(awready, "AW can arrive first");
        edge_cycle();
        awvalid = 0;
        awaddr = 'h14;
        repeat (3) begin
            require(!awready && wready && !bvalid, "unpaired AW waits for W");
            edge_cycle();
        end
        check_reg('h0c, 0);
        wdata = 'h1234;
        wstrb = 4'hf;
        wvalid = 1;
        edge_cycle();
        wvalid = 0;
        edge_cycle();
        repeat (3) begin
            require(bvalid && bresp === OKAY && !awready && !wready, "B response stalls");
            edge_cycle();
        end
        check_reg('h0c, 'h1234);
        check_reg('h14, 0);
        take_write_response(OKAY);

        wdata = 'h5678;
        wstrb = 4'hf;
        wvalid = 1;
        #1;
        require(wready, "W can arrive first");
        edge_cycle();
        wvalid = 0;
        wdata = 0;
        wstrb = 0;
        repeat (3) begin
            require(awready && !wready && !bvalid, "unpaired W waits for AW");
            edge_cycle();
        end
        check_reg('h14, 0);
        awaddr = 'h14;
        awvalid = 1;
        edge_cycle();
        awvalid = 0;
        edge_cycle();
        take_write_response(OKAY);
        check_reg('h14, 'h5678);
    endtask

    task automatic check_backpressure_and_irq;
        write_reg('h24, 1);
        write_reg('h10, 2);
        write_reg('h08, 1);

        // A partial RESET must leave the active job intact.
        write_reg('h08, 4, 4'h1, SLVERR);
        check_reg('h20, 5);
        check_reg('h04, 1);
        check_reg('h0c, 'h1234);
        require(!irq, "protocol errors do not raise completion IRQ");
        accept_read('h04);
        check_read_response(1);

        // Stall a second read at AR while the first BUSY snapshot is held.
        araddr = 'h04;
        arvalid = 1;
        repeat (2) begin
            require(!arready, "second read waits at AR");
            step(1);
            check_read_response(1);
        end
        require(irq, "completion raises IRQ with R stalled");
        take_read_response(1);
        require(arready, "AR becomes ready after accepting the snapshot");
        edge_cycle();
        arvalid = 0;
        take_read_response(2);
        check_reg('h18, 'h444c);
        check_reg('h28, 2);

        // Read and write target the single core port on the commit edge.
        // A stalled B must not reapply ACK or prevent the read from finishing.
        awaddr = 'h08;
        wdata = 2;
        wstrb = 4'hf;
        awvalid = 1;
        wvalid = 1;
        edge_cycle();
        awvalid = 0;
        wvalid = 0;
        araddr = 'h04;
        arvalid = 1;
        #1;
        require(!arready && !bvalid && irq, "write commit wins arbitration");
        edge_cycle();
        require(!irq && arready && bvalid, "ACK clears IRQ before accepting delayed AR");
        edge_cycle();
        arvalid = 0;
        take_read_response(0);
        check_reg('h20, 0);
        take_write_response(OKAY);

        write_reg('h0c, 0, 4'h0, SLVERR);
        check_reg('h0c, 'h1234);
        check_reg('h20, 5);
        write_reg(32'h1000_0024, 0, 4'hf, SLVERR);
        check_reg('h24, 1);
        check_reg(32'h1000_0024, 0);
        require(!irq, "invalid offsets do not generate IRQ");
    endtask

    task automatic check_reset_while_pending;
        awaddr = 'h24;
        awvalid = 1;
        edge_cycle();
        awvalid = 0;
        platform_reset();
        require(awready && wready, "reset discards orphaned AW");

        wdata = 1;
        wstrb = 4'hf;
        wvalid = 1;
        edge_cycle();
        wvalid = 0;
        edge_cycle();
        require(!bvalid, "post-reset W cannot consume stale AW");
        platform_reset();
        require(awready && wready, "reset discards orphaned W");

        awaddr = 'h24;
        awvalid = 1;
        edge_cycle();
        awvalid = 0;
        edge_cycle();
        require(!bvalid, "post-reset AW cannot consume stale W");
        wvalid = 1;
        edge_cycle();
        wvalid = 0;
        edge_cycle();
        accept_read('h24);
        require(bvalid && rvalid, "both responses active before reset");
        platform_reset();
        require(!bvalid && !rvalid, "reset responses stay retired");
        check_reg('h24, 0);
        check_reg('h28, 0);
    endtask

    initial begin
        reg [4095:0] vectors, wave;
        int start_checks;
        if (!$value$plusargs("vectors=%s", vectors)) vectors = "vectors.txt";
        if ($value$plusargs("wave=%s", wave)) begin
            $dumpfile(wave);
            $dumpvars(0, dut);
        end
        run_vectors(vectors);
        start_checks = checks;
        platform_reset();
        check_split_writes();
        check_backpressure_and_irq();
        check_reset_while_pending();
        $display("PASS AXI channel ordering, stalls, strobes, IRQ and reset: %0d checks", checks - start_checks);
        $finish;
    end
endmodule

`default_nettype wire
