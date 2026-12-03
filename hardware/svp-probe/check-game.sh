#!/bin/sh
set -eu
core=$(realpath "$1")
rom=$(realpath "$2")
bench=$(dirname "$(realpath "$0")")/tb_game.vhd
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
svp="$core/rtl/SVP"
ghdl -a --std=08 -fsynopsys "$core/sim/svp_race/sim_ram.vhd" \
    "$svp/SSP160x_PKG.vhd" "$svp/SSP160x.vhd" "$svp/SVP.vhd" "$bench"
ghdl -r --std=08 -fsynopsys tb_game -gimage="$rom" --ieee-asserts=disable --assert-level=failure
