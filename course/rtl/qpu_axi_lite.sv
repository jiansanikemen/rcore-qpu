`timescale 1ns/1ps
`default_nettype none

module qpu_axi_lite (
    input  wire        aclk,
    input  wire        aresetn,
    input  wire        tick_i,
    input  wire [31:0] s_axi_awaddr,
    input  wire [2:0]  s_axi_awprot,
    input  wire        s_axi_awvalid,
    output wire        s_axi_awready,
    input  wire [31:0] s_axi_wdata,
    input  wire [3:0]  s_axi_wstrb,
    input  wire        s_axi_wvalid,
    output wire        s_axi_wready,
    output reg  [1:0]  s_axi_bresp,
    output wire        s_axi_bvalid,
    input  wire        s_axi_bready,
    input  wire [31:0] s_axi_araddr,
    input  wire [2:0]  s_axi_arprot,
    input  wire        s_axi_arvalid,
    output wire        s_axi_arready,
    output reg  [31:0] s_axi_rdata,
    output wire [1:0]  s_axi_rresp,
    output wire        s_axi_rvalid,
    input  wire        s_axi_rready,
    output wire        irq_o
);
    localparam [1:0] OKAY = 2'b00, SLVERR = 2'b10;

    reg aw_pending, w_pending, b_valid, r_valid;
    reg [31:0] write_addr, write_data;
    reg [3:0] write_strobes;
    wire write_commit = aresetn && aw_pending && w_pending;
    wire [31:0] reg_addr = write_commit ? write_addr : s_axi_araddr;
    wire [31:0] reg_data;
    wire malformed_write = write_strobes != 4'hf ||
                           write_addr[1:0] != 0 || write_addr > 32'h2c;
    wire unused_prot = &{1'b0, s_axi_awprot, s_axi_arprot};

    // Each write channel can arrive first. Retire the response before
    // accepting another pair. A pending read response uses its own buffer.
    assign s_axi_awready = aresetn && !aw_pending && !b_valid;
    assign s_axi_wready  = aresetn && !w_pending && !b_valid;
    assign s_axi_arready = aresetn && !r_valid && !write_commit;
    assign s_axi_bvalid  = aresetn && b_valid;
    assign s_axi_rvalid  = aresetn && r_valid;
    assign s_axi_rresp   = OKAY;

    qpu_regs regs (
        .clk_i(aclk), .rst_i(!aresetn), .tick_i(tick_i), .addr_i(reg_addr),
        .wr_i(write_commit), .wstrb_i(write_strobes), .wdata_i(write_data),
        .rdata_o(reg_data), .irq_o(irq_o)
    );

    always @(posedge aclk) begin
        if (!aresetn) begin
            aw_pending    <= 0;
            w_pending     <= 0;
            b_valid       <= 0;
            r_valid       <= 0;
            write_addr    <= 0;
            write_data    <= 0;
            write_strobes <= 0;
            s_axi_bresp   <= OKAY;
            s_axi_rdata   <= 0;
        end else begin
            if (s_axi_awvalid && s_axi_awready) begin
                write_addr <= s_axi_awaddr;
                aw_pending <= 1;
            end
            if (s_axi_wvalid && s_axi_wready) begin
                write_data    <= s_axi_wdata;
                write_strobes <= s_axi_wstrb;
                w_pending     <= 1;
            end
            if (write_commit) begin
                aw_pending  <= 0;
                w_pending   <= 0;
                b_valid     <= 1;
                s_axi_bresp <= malformed_write ? SLVERR : OKAY;
            end else if (s_axi_bready) begin
                b_valid <= 0;
            end

            // A write commit owns the core address port. Otherwise take
            // a pre-edge snapshot on AR and retain it until the R handshake.
            if (s_axi_arvalid && s_axi_arready) begin
                s_axi_rdata <= reg_data;
                r_valid     <= 1;
            end else if (s_axi_rready) begin
                r_valid <= 0;
            end
        end
    end
endmodule

`default_nettype wire
