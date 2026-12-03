// Simulate the cartridge select and backup paths. Other peripherals are uninstantiated.
module dpram_dif #(parameter AW=8, DW=8, BW=7, W=16)
(input clock, input [AW-1:0] address_a, input [DW-1:0] data_a,
 input wren_a, output reg [DW-1:0] q_a,
 input [BW-1:0] address_b, input [W-1:0] data_b, input wren_b, output reg [W-1:0] q_b);
    reg [7:0] bytes[0:(1<<AW)-1];
    always @(posedge clock) begin
        if (wren_a) bytes[address_a] <= data_a;
        if (wren_b) {bytes[{address_b,1'b1}],bytes[{address_b,1'b0}]} <= data_b;
        q_a <= bytes[address_a];
        q_b <= {bytes[{address_b,1'b1}],bytes[{address_b,1'b0}]};
    end
endmodule

module tb_cartridge;
    reg clk=0, dl=0, wr=0, lwr=0, cs=0, file_wr=0;
    reg [24:0] offset=0;
    reg [15:0] data=0, cpu_data=0, file_data=0;
    reg [23:1] addr=0;
    reg [14:0] file_addr=0;
    wire [15:0] file_out, cart_out;
    wire dirty;
    always #5 clk=~clk;
    cartridge dut(.clk(clk),.clk_ram(clk),.reset(1'b0),.cart_ms(1'b0),
        .cart_dl(dl),.cart_dl_wr(wr),.cart_dl_addr(offset),.cart_dl_data(data),
        .cart_cs(cs),.cart_addr(addr),.cart_oe(!lwr),.cart_lwr(lwr),.cart_uwr(1'b0),
        .cart_data_wr(cpu_data),.cart_data(cart_out),.cart_dma(1'b0),
        .save_wr(file_wr),.save_di(file_data),.save_addr(file_addr),.save_do(file_out),.save_change(dirty));
    task tick; @(negedge clk); endtask
    task header(input integer byte_offset,input [15:0] value);
        offset=byte_offset; data={value[7:0],value[15:8]}; wr=1; tick;
    endtask
    task cpu_write(input integer location,input [7:0] value);
        addr=location>>1; cpu_data=value; cs=1; lwr=1; #1;
        if(dirty!==1 || dut.sram_wren!==0) $fatal(1,"save write misrouted");
        tick; lwr=0;
    endtask
    task cpu_read(input integer location,input [7:0] value);
        addr=location>>1; cs=1; tick; tick;
        if(cart_out[7:0]!==value) $fatal(1,"CPU read %h got %h",location,cart_out);
    endtask
    initial begin
        // Tie off the separate HDL SVP instance and unrelated mapper outputs.
        force dut.svp_dtack_n=1;
        force dut.svp_dram_we=0;
        force dut.sf_cs=0;
        force dut.chk_cs=0;
        tick; dl=1; tick;
        header('h180,"GM"); header('h182," 0"); header('h184,"00");
        header('h186,"00"); header('h188,"00"); header('h18a,"2-");
        header('h190,"JM"); header('h1c8,"SV"); header('h1ca,'h1001); header('h1cc,0);
        wr=0; dl=0; tick;
        if({dut.stunts_cart,dut.svp_quirk,dut.noram_quirk}!==3'b111) $fatal(1,"header detection");
        cpu_write('h200001,'h12); cpu_write('h200003,'h34); cpu_write('h20ffff,'hab);
        cpu_read('h200001,'h12); cpu_read('h20ffff,'hab);
        file_addr=0; tick; if(file_out!==16'h3412) $fatal(1,"backup file byte order");
        file_addr='h4000; file_wr=1; file_data=0; tick; file_wr=0;
        if(file_out!==16'hffff) $fatal(1,"file padding");
        cpu_read('h200001,'h12);
        file_addr='h3fff; file_wr=1; file_data='hcafe; tick; file_wr=0;
        cpu_read('h20fffd,'hfe); cpu_read('h20ffff,'hca);
        // Exercise all 32 KiB in both directions, including address-line aliasing.
        for(integer i=0;i<32768;i++)
            cpu_write('h200001+i*2, i^(i>>7));
        for(integer i=0;i<16384;i++) begin
            reg [7:0] lo,hi;
            lo=(2*i)^((2*i)>>7); hi=(2*i+1)^((2*i+1)>>7);
            file_addr=i; tick;
            if(file_out!=={hi,lo}) $fatal(1,"backup read at %h",i);
            file_wr=1; file_data=~{hi,lo}; tick; file_wr=0;
        end
        for(integer i=0;i<32768;i++)
            cpu_read('h200001+i*2, ~(i^(i>>7)));
        addr='h300000>>1; lwr=1; #1;
        if(dut.stunts_save_wr!==0 || dirty!==0) $fatal(1,"DRAM dirtied save");
        lwr=0; dl=1; tick;
        if(dut.stunts_cart!==0 || dut.svp_quirk!==0) $fatal(1,"stale cartridge identity");
        header('h180,"GM"); header('h182," M"); header('h184,"K-");
        header('h186,"12"); header('h188,"29"); header('h18a," -");
        header('h190,"J "); header('h1c8,"SV"); header('h1ca,'h1001); tick;
        if(dut.stunts_cart!==0 || dut.svp_quirk!==1) $fatal(1,"Virtua Racing regression");
        $display("cartridge selects, independent save writes and SD round trip passed");
        $finish;
    end
endmodule
