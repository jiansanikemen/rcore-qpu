`timescale 1ns/1ps
`default_nettype none

module qpu_u280 (
    input  wire        ap_clk,
    input  wire        ap_rst_n,
    input  wire [11:0] s_axi_qpu_awaddr,
    input  wire  [2:0] s_axi_qpu_awprot,
    input  wire        s_axi_qpu_awvalid,
    input  wire [31:0] s_axi_qpu_wdata,
    input  wire  [3:0] s_axi_qpu_wstrb,
    input  wire        s_axi_qpu_wvalid,
    input  wire        s_axi_qpu_bready,
    input  wire [11:0] s_axi_qpu_araddr,
    input  wire  [2:0] s_axi_qpu_arprot,
    input  wire        s_axi_qpu_arvalid,
    input  wire        s_axi_qpu_rready,
    output wire        s_axi_qpu_awready,
    output wire        s_axi_qpu_wready,
    output wire  [1:0] s_axi_qpu_bresp,
    output wire        s_axi_qpu_bvalid,
    output wire        s_axi_qpu_arready,
    output wire [31:0] s_axi_qpu_rdata,
    output wire  [1:0] s_axi_qpu_rresp,
    output wire        s_axi_qpu_rvalid
);
    // Platform clock ID 2 is 100 MHz. Advance the QPU at 1 MHz.
    reg [6:0] tick_count;
    wire tick = tick_count == 7'd99;
    wire unused_irq;

    always @(posedge ap_clk) begin
        if (!ap_rst_n || tick)
            tick_count <= 0;
        else
            tick_count <= tick_count + 7'd1;
    end

    qpu_axi_lite qpu (
        .aclk(ap_clk), .aresetn(ap_rst_n), .tick_i(tick),
        .s_axi_awaddr({20'b0, s_axi_qpu_awaddr}),
        .s_axi_awprot(s_axi_qpu_awprot),
        .s_axi_awvalid(s_axi_qpu_awvalid),
        .s_axi_awready(s_axi_qpu_awready),
        .s_axi_wdata(s_axi_qpu_wdata),
        .s_axi_wstrb(s_axi_qpu_wstrb),
        .s_axi_wvalid(s_axi_qpu_wvalid),
        .s_axi_wready(s_axi_qpu_wready),
        .s_axi_bresp(s_axi_qpu_bresp),
        .s_axi_bvalid(s_axi_qpu_bvalid),
        .s_axi_bready(s_axi_qpu_bready),
        .s_axi_araddr({20'b0, s_axi_qpu_araddr}),
        .s_axi_arprot(s_axi_qpu_arprot),
        .s_axi_arvalid(s_axi_qpu_arvalid),
        .s_axi_arready(s_axi_qpu_arready),
        .s_axi_rdata(s_axi_qpu_rdata),
        .s_axi_rresp(s_axi_qpu_rresp),
        .s_axi_rvalid(s_axi_qpu_rvalid),
        .s_axi_rready(s_axi_qpu_rready),
        .irq_o(unused_irq)
    );
endmodule

`default_nettype wire
