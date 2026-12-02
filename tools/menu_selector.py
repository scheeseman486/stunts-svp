"""Shared corner-selector policy for menus and editor buttons.

Cadence follows original DOS asmorig/seg008.asm mouse_timer_sprite_unk and
asmorig/seg012.asm timer_setup_interrupt: 30/60 timer ticks, PIT divisor 0x2e9c.
"""
import numpy as np

PIT_HZ=1193182
PIT_DIVISOR=0x2e9c
PERIOD_TICKS=60
SWITCH_TICKS=30
PALETTE_BANK=3
COLOUR_SLOTS=(4,8)  # Stable common UI bank: DOS yellow and magenta.

def applies_to(menu_id,control='screen'):
 return menu_id!='intro' and (menu_id!='track-editor' or control=='button')

def phase_at(elapsed_ms):
 ticks=max(0,int(elapsed_ms*PIT_HZ/(PIT_DIVISOR*1000)))
 counter=(ticks-1)%PERIOD_TICKS+1 if ticks else 0
 return int(counter>SWITCH_TICKS)

def corner_pixels(phase=0):
 pixels=np.zeros((8,8),np.uint8)
 pixels[:2,:7]=COLOUR_SLOTS[phase]
 pixels[:7,:2]=COLOUR_SLOTS[phase]
 return pixels

def corner_positions(bounds):
 """8px sprite origins; compensate the flipped pattern's transparent edge."""
 l,r,t,b=[bounds[k]for k in ['left','right','top','bottom']]
 return [(l,t,0),(r-7,t,0x800),(l,b-7,0x1000),(r-7,b-7,0x1800)]

def policy():
 return dict(style='corner-brackets',arm_length_pixels=7,arm_width_pixels=2,
             corner_origin_adjustments=dict(top_left=[0,0],top_right=[1,0],bottom_left=[0,1],bottom_right=[1,1]),
             colours=['yellow','magenta'],palette_bank=PALETTE_BANK,colour_slots=list(COLOUR_SLOTS),
             pit_hz=PIT_HZ,pit_divisor=PIT_DIVISOR,period_ticks=PERIOD_TICKS,switch_after_tick=SWITCH_TICKS,
             phase_duration_ms=SWITCH_TICKS*PIT_DIVISOR*1000/PIT_HZ,
             reset_on_selection_change=True,reset_on_screen_entry=True,
             update='Swap four sprite pattern references; no CRAM write.',
             applies_to='All menu screens and track-editor buttons',excluded_screens=['track-editor lists and part picker'],
             original_sources=['third_party/restunts-bb11/src/restunts/asmorig/seg008.asm:mouse_timer_sprite_unk',
                               'third_party/restunts-bb11/src/restunts/asmorig/seg012.asm:timer_setup_interrupt'])
