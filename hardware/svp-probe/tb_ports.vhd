library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.env.all;

entity tb_ports is
    generic (kernel : string; mode : natural;
             stunts_profile : std_logic := '0');
end entity;

architecture test of tb_ports is
    subtype word is std_logic_vector(15 downto 0);
    type words is array (natural range <>) of word;
    impure function read_kernel return words is
        type bytes is file of character;
        file source : bytes open read_mode is kernel;
        variable image : words(0 to 2047) := (others => x"0000");
        variable hi, lo : character;
        variable i : natural := 0;
    begin
        while not endfile(source) loop
            read(source, hi);
            read(source, lo);
            image(i) := std_logic_vector(to_unsigned(character'pos(hi)*256 + character'pos(lo), 16));
            i := i+1;
        end loop;
        return image;
    end;
    constant rom : words := read_kernel;
    signal clk, ce, reset_n, sel, ack, req, rnw, we : std_logic := '0';
    signal dtack_n : std_logic;
    signal host_addr : std_logic_vector(23 downto 1);
    signal rom_addr : std_logic_vector(20 downto 1);
    signal din, dout, dram_addr, dram_out, rom_data : word;
    signal writes : words(0 to 2) := (others => x"0000");
begin
    clk <= not clk after 10 ns;
    dut : entity work.SVP port map (
        STUNTS_PORT_MODE=>stunts_profile, CLK=>clk, CE=>ce, RST_N=>reset_n, ENABLE=>'1',
        BUS_A=>host_addr, BUS_DI=>din, BUS_DO=>dout, BUS_SEL=>sel,
        BUS_RNW=>rnw, BUS_DTACK_N=>dtack_n, DMA_ACTIVE=>'0',
        ROM_A=>rom_addr, ROM_DI=>rom_data, ROM_REQ=>req, ROM_ACK=>ack,
        DRAM_A=>dram_addr, DRAM_DI=>x"0000", DRAM_DO=>dram_out, DRAM_WE=>we);
    process(clk) begin
        if rising_edge(clk) then
            ce <= reset_n and not ce;
            if req /= ack then
                rom_data <= rom(to_integer(unsigned(rom_addr)));
                ack <= req;
            end if;
            if we = '1' and unsigned(dram_addr) <= 2 then
                writes(to_integer(unsigned(dram_addr))) <= dram_out;
            end if;
        end if;
    end process;
    process begin
        wait for 200 ns;
        reset_n <= '1';
        wait for 10 us;
        host_addr <= std_logic_vector(to_unsigned(16#a15000#/2, 23));
        din <= std_logic_vector(to_unsigned(mode, 16));
        sel <= '1';
        wait until dtack_n = '0' for 1 us;
        assert dtack_n = '0' severity failure;
        sel <= '0';
        wait until writes(2) = x"5a7e" for 100 us;
        assert writes(2) = x"5a7e" report "PM4 completion timeout" severity failure;
        host_addr <= std_logic_vector(to_unsigned(16#a15004#/2, 23));
        rnw <= '1';
        sel <= '1';
        wait until dtack_n = '0' for 1 us;
        assert dtack_n = '0' severity failure;
        report "ST=" & integer'image(mode) & " PM2=" & to_hstring(writes(0)) &
               " PM3=" & to_hstring(writes(1)) & " status=" & to_hstring(dout);
        if mode=16#20# and stunts_profile='0' then
            assert writes(0)=x"0000" and writes(1)=x"0000" and dout(0)='1' severity failure;
        else
            assert writes(0)=x"2468" and writes(1)=x"3579" and dout(0)='0' severity failure;
        end if;
        finish;
    end process;
end architecture;
