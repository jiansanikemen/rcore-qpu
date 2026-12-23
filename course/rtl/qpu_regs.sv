`timescale 1ns/1ps
`default_nettype none

// One accepted register write per wr_i edge. Reads are combinational.
// addr_i is a relative byte offset, not a word index or physical address.
module qpu_regs (
    input  wire        clk_i,
    input  wire        rst_i,
    input  wire        tick_i,
    input  wire [31:0] addr_i,
    input  wire        wr_i,
    input  wire [3:0]  wstrb_i,
    input  wire [31:0] wdata_i,
    output reg  [31:0] rdata_o,
    output wire        irq_o
);
    localparam [31:0] VERSION = 'h00, STATUS = 'h04, CONTROL = 'h08,
                      JOB_ID = 'h0c, EXEC_TICKS = 'h10, SEED = 'h14,
                      RESULT = 'h18, IRQ_STATUS = 'h1c, ERROR_CODE = 'h20,
                      IRQ_ENABLE = 'h24, BUSY_LO = 'h28, BUSY_HI = 'h2c;
    localparam [31:0] START = 1, ACK = 2, RESET = 4;
    localparam [1:0] IDLE = 0, BUSY = 1, DONE = 2, ERROR = 3;
    localparam [2:0] NONE = 0, BAD_CMD = 1, BAD_STATE = 2, BAD_DELAY = 3,
                     BAD_ACCESS = 5;

    reg [1:0] state;
    reg [2:0] error_code;
    reg [31:0] job_id, exec_ticks, seed, result, remaining;
    reg [63:0] busy_cycles;
    reg irq_enable;

    wire pending = (state == DONE) || (state == ERROR);
    wire full_word = (wstrb_i == 4'hf);
    wire soft_reset = wr_i && full_word && addr_i == CONTROL && wdata_i == RESET;
    assign irq_o = irq_enable && pending;

    always @* begin
        case (addr_i)
            VERSION:    rdata_o = 32'h00010000;
            STATUS:     rdata_o = {30'b0, state};
            JOB_ID:     rdata_o = job_id;
            EXEC_TICKS: rdata_o = exec_ticks;
            SEED:       rdata_o = seed;
            RESULT:     rdata_o = result;
            IRQ_STATUS: rdata_o = {31'b0, pending};
            ERROR_CODE: rdata_o = {29'b0, error_code};
            IRQ_ENABLE: rdata_o = {31'b0, irq_enable};
            BUSY_LO:    rdata_o = busy_cycles[31:0];
            BUSY_HI:    rdata_o = busy_cycles[63:32];
            default:    rdata_o = 32'b0;
        endcase
    end

    always @(posedge clk_i) begin
        if (rst_i || soft_reset) begin
            state      <= IDLE;
            job_id     <= 0;
            exec_ticks <= 0;
            seed       <= 0;
            remaining  <= 0;
            result     <= 0;
            error_code <= NONE;
            if (rst_i) begin
                irq_enable  <= 0;
                busy_cycles <= 0;
            end
        end else begin
            // Only the pre-edge BUSY state can consume a tick. Ordinary
            // register writes cannot suppress it, even on the last tick.
            if (tick_i && state == BUSY) begin
                busy_cycles <= busy_cycles + 64'd1;
                remaining   <= remaining - 32'd1;
                if (remaining == 1) begin
                    state  <= DONE;
                    result <= seed ^ job_id;
                end
            end

            if (wr_i) begin
                if (!full_word) begin
                    error_code <= BAD_ACCESS;
                end else case (addr_i)
                    IRQ_ENABLE: irq_enable <= wdata_i[0];
                    // The staging bank also holds the active job. It is
                    // frozen from START through completion until ACK.
                    JOB_ID, EXEC_TICKS, SEED: begin
                        if (state != IDLE)
                            error_code <= BAD_STATE;
                        else if (addr_i == JOB_ID)
                            job_id <= wdata_i;
                        else if (addr_i == EXEC_TICKS)
                            exec_ticks <= wdata_i;
                        else
                            seed <= wdata_i;
                    end
                    CONTROL: case (wdata_i)
                        START: begin
                            if (state != IDLE) begin
                                error_code <= BAD_STATE;
                            end else begin
                                result     <= 0;
                                remaining  <= exec_ticks;
                                state      <= (exec_ticks == 0) ? ERROR : BUSY;
                                error_code <= (exec_ticks == 0) ? BAD_DELAY : NONE;
                            end
                        end
                        ACK: begin
                            if (pending) begin
                                state      <= IDLE;
                                result     <= 0;
                                error_code <= NONE;
                            end else begin
                                error_code <= BAD_STATE;
                            end
                        end
                        // Exact RESET was already decoded above.
                        default: error_code <= BAD_CMD;
                    endcase
                    default: error_code <= BAD_ACCESS;
                endcase
            end
        end
    end
endmodule

`default_nettype wire
