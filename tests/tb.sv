module tb;
    reg clk = 0;
    reg rst, in_valid, cut, v0, v1, out_ready;
    reg [3:0] m0, m1;
    reg [15:0] next_pairs;
    reg [7:0] next_lags;
    wire in_ready, out_valid;
    wire [31:0] out_word;
    photon_frames dut(.*);

    reg [37:0] stimulus;
    reg [33:0] expected;
    integer fields, stream, cycle;
    initial begin
        stream = $fopen("vectors.txt", "r");
        if (!stream) $fatal(1,"cannot open vectors.txt");
        cycle = 0;
        fields = $fscanf(stream,"%h %h",stimulus,expected);
        while (fields == 2) begin
            {rst,in_valid,cut,v0,v1,m0,m1,next_pairs,next_lags,out_ready} = stimulus;
            // Observe the settled old-state pins before each rising edge.
            #1;
            if ({in_ready,out_valid,out_word} !== expected)
                $fatal(1,"cycle %0d: handshake/word=%h expected=%h stimulus=%h",
                       cycle,{in_ready,out_valid,out_word},expected,stimulus);
            clk = 1;
            #1;
            clk = 0;
            #1;
            cycle = cycle+1;
            fields = $fscanf(stream,"%h %h",stimulus,expected);
        end
        if (!$feof(stream)) $fatal(1,"malformed vector at cycle %0d",cycle);
        $fclose(stream);
        $display("Icarus matched all public pins on %0d clock edges", cycle);
        $finish;
    end
endmodule
