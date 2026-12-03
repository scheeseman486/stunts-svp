-- Exercise the cartridge's actual dispatcher and geometry overlay on stock SVP RTL.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.env.all;

entity tb_game is
    generic (image : string);
end entity;

architecture test of tb_game is
    subtype word is std_logic_vector(15 downto 0);
    type words is array (natural range <>) of word;
    signal clk, ce, reset_n, sel, req, ack, write_enable : std_logic := '0';
    signal rnw : std_logic := '1';
    signal dtack_n : std_logic;
    signal addr : std_logic_vector(23 downto 1);
    signal rom_addr : std_logic_vector(20 downto 1);
    signal din, dout, rom_data, ram_addr, ram_data, ram_out : word;
begin
    clk <= not clk after 10 ns;
    dut : entity work.SVP port map (
        CLK=>clk, CE=>ce, RST_N=>reset_n, ENABLE=>'1',
        BUS_A=>addr, BUS_DI=>din, BUS_DO=>dout, BUS_SEL=>sel,
        BUS_RNW=>rnw, BUS_DTACK_N=>dtack_n, DMA_ACTIVE=>'0',
        ROM_A=>rom_addr, ROM_DI=>rom_data, ROM_REQ=>req, ROM_ACK=>ack,
        DRAM_A=>ram_addr, DRAM_DI=>ram_data, DRAM_DO=>ram_out, DRAM_WE=>write_enable);

    process
        type bytes is file of character;
        file source : bytes open read_mode is image;
        variable rom : words(0 to 1048575);
        variable ram : words(0 to 65535) := (others => x"0000");
        variable hi,lo : character;
        variable i : natural;
    begin
        for n in rom'range loop
            read(source, hi); read(source, lo);
            rom(n) := std_logic_vector(to_unsigned(character'pos(hi)*256 + character'pos(lo), 16));
        end loop;
        assert endfile(source) report "expected 2 MiB ROM" severity failure;
        assert rom(16#180#/2)=x"474d" and rom(16#182#/2)=x"2030" and
               rom(16#184#/2)=x"3030" and rom(16#186#/2)=x"3030" and
               rom(16#188#/2)=x"3030" and rom(16#18a#/2)=x"322d"
            report "expected Stunts product ID 00000002" severity failure;
        loop
            wait until rising_edge(clk);
            ce <= reset_n and not ce;
            if req /= ack then
                rom_data <= rom(to_integer(unsigned(rom_addr)));
                ack <= req;
            end if;
            if not is_x(ram_addr) then
                i := to_integer(unsigned(ram_addr));
                if write_enable='1' then ram(i) := ram_out; end if;
                ram_data <= ram(i);
            end if;
        end loop;
    end process;

    process
        procedure cycle(a : natural; reading : std_logic; data : word; variable result : out word) is
        begin
            wait until falling_edge(clk);
            addr <= std_logic_vector(to_unsigned(a/2,23));
            sel <= '1'; rnw <= reading; din <= data;
            wait until dtack_n='0' for 2 us;
            assert dtack_n='0' report "host bus timeout" severity failure;
            result := dout;
            wait until falling_edge(clk); sel <= '0';
            wait until dtack_n='1' for 2 us;
            assert dtack_n='1' severity failure;
        end;
        procedure reply(expected : word) is
            variable status, actual : word;
        begin
            for i in 0 to 50000 loop
                cycle(16#a15004#, '1', x"0000", status);
                if status(0)='1' then
                    cycle(16#a15000#, '1', x"0000", actual);
                    assert actual=expected report "unexpected reply " & to_hstring(actual) severity failure;
                    return;
                end if;
            end loop;
            assert false report "timeout waiting for " & to_hstring(expected) severity failure;
        end;
        -- Identity Q14 transform with a nonzero translation and a signed input.
        constant config : words(0 to 16) := (
            0=>x"8001",1=>x"b000",2=>x"0818",3=>x"0001",4=>x"e000",
            5=>x"4000",9=>x"4000",13=>x"4000",
            14=>x"0008",15=>x"000c",16=>x"0080", others=>x"0000");
        constant input : words(0 to 2) := (x"0003", x"fffb", x"0009");
        variable value : word;
    begin
        wait for 200 ns; reset_n <= '1';
        reply(x"b007");
        for i in config'range loop
            cycle(16#31f000#+2*i,'0',config(i),value);
        end loop;
        cycle(16#a15000#,'0',x"8001",value);
        reply(x"8001");
        for i in 0 to 2 loop
            cycle(16#31c000#+2*i,'1',x"0000",value);
            assert value=config(14+i) report "vertex word " & integer'image(i) & " = " & to_hstring(value) severity failure;
        end loop;
        -- Reuse the loaded geometry overlay for a second command.
        for i in input'range loop
            cycle(16#316000#+2*i,'0',input(i),value);
        end loop;
        cycle(16#31f000#,'0',x"8002",value);
        cycle(16#a15000#,'0',x"8002",value);
        reply(x"8002");
        for i in input'range loop
            cycle(16#31c000#+2*i,'1',x"0000",value);
            assert signed(value)=signed(config(14+i))+signed(input(i))
                report "second vertex word " & integer'image(i) & " = " & to_hstring(value) severity failure;
        end loop;
        report "production boot, overlay load, transformed vertex and completion passed";
        finish;
    end process;
end architecture;
