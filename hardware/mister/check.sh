#!/bin/sh
# Run inside the project's build_resources wrapper. Inputs are the patched
# MegaDrive source tree and the assembled ports.bin from the diagnostic.
set -eu
core=$(realpath "$1")
kernel=$(realpath "$2")
tests=$(dirname "$(realpath "$0")")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
svp="$core/rtl/SVP"
ghdl -a --std=08 -fsynopsys "$core/sim/svp_race/sim_ram.vhd" "$svp/SSP160x_PKG.vhd" \
    "$svp/SSP160x.vhd" "$svp/SVP.vhd" "$tests/../svp-probe/tb_ports.vhd" "$core/sim/svp_race/tb_svp_race.vhd"
for profile in "'0'" "'1'"; do
    for mode in 32 96; do
        ghdl -r --std=08 -fsynopsys tb_ports -gkernel="$kernel" -gmode="$mode" \
            -gstunts_profile="$profile" --ieee-asserts=disable-at-0 --assert-level=failure
    done
done
ghdl -r --std=08 -fsynopsys tb_svp_race --ieee-asserts=disable-at-0 --assert-level=failure
# Icarus 11 cannot parse the upstream unpacked EEPROM lookup initializer.
# Expand that constant into equivalent continuous assignments for simulation.
awk '/^wire \[12:0\] eeprom_mask\[8\] =/ {
    sub(/^.*\{/, ""); sub(/\}.*/, ""); n=split($0,a,",");
    if(n!=8) exit 1;
    print "wire [12:0] eeprom_mask[8];";
    for(i=1;i<=n;i++) print "assign eeprom_mask[" i-1 "] = " a[i] ";";
    next
}
# Quartus accepts procedural assignments to these net declarations.
# Icarus requires variables and element-wise array initialization.
/^wire .*(sram_addr|sram_di|sram_wren|sram2_addr|sram2_di|sram2_wren|md_eeprom_data|ms_cart_addr);/ {sub(/^wire /,"logic ")}
/md_bank\[8\] =/ {print "reg [5:0] md_bank[8]; initial for(int i=0;i<8;i++) md_bank[i]=i;"; next}
/md_bank <= .*0,1,2,3/ {print "for(int i=0;i<8;i++) md_bank[i]<=i;"; next}
/ms_bank +<= .*0,1,2,3/ {print "for(int i=0;i<4;i++) ms_bank[i]<=i;"; next}
{print}' "$core/rtl/cartridge.sv" > cartridge.sv
iverilog -g2012 -i -s tb_cartridge -o cartridge cartridge.sv "$tests/tb_cartridge.sv"
vvp cartridge
