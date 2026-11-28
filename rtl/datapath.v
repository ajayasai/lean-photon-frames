// Two valid lanes are successive sample ticks. An invalid lane consumes no time.
module ph_history (
    input wire [31:0] history,
    input wire v0, v1,
    input wire [3:0] m0, m1,
    output wire [31:0] past1, updated
);
    assign past1 = v0 ? {history[27:0], m0} : history;
    assign updated = v1 ? {past1[27:0], m1} : past1;
endmodule

// A bin contains a sticky overflow indicator followed by its unsigned count.
module ph_bin (
    input wire [16:0] a, b, c,
    input wire [1:0] wr, next_wr,
    input wire take, seal, hit0, hit1,
    output wire [16:0] na, nb, nc
);
    wire [16:0] active = wr == 2'd0 ? a : wr == 2'd1 ? b : c;
    wire [1:0] increment = {hit0 & hit1, hit0 ^ hit1};
    wire [16:0] total = {1'b0, active[15:0]} + {15'd0, increment};
    wire [16:0] result = {active[16] | total[16], total[16] ? 16'hffff : total[15:0]};

    assign na = seal && next_wr == 2'd0 ? 17'd0 : take && wr == 2'd0 ? result : a;
    assign nb = seal && next_wr == 2'd1 ? 17'd0 : take && wr == 2'd1 ? result : b;
    assign nc = seal && next_wr == 2'd2 ? 17'd0 : take && wr == 2'd2 ? result : c;
endmodule

// One transfer of 32 bits, most significant bit first, with polynomial x^16+x^12+x^5+1.
module ph_crc (
    input wire [15:0] crc,
    input wire [31:0] data,
    output wire [15:0] updated_crc
);
    wire [15:0] remainder [0:32];
    assign remainder[0] = crc;
    genvar n;
    generate for (n = 0; n < 32; n = n + 1) begin : stages
        wire feedback = remainder[n][15] ^ data[31-n];
        wire [15:0] shifted = {remainder[n][14:0], 1'b0};
        assign remainder[n+1] = shifted ^ (feedback ? 16'h1021 : 16'd0);
    end endgenerate
    assign updated_crc = remainder[32];
endmodule
