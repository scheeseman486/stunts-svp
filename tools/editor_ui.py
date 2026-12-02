"""Bake opaque, immutable dialog cells; mutable text still uses the compositor.

The native renderer's frozen pixel comparisons qualify this layout against the
original C command stream, including partial cells at the dialog boundaries.
"""
import numpy as np
import re

from project_paths import ROOT

def dialog_outline(image,x,y,w,h,ink):
    image[y,x:x+w]=image[y+h-1,x:x+w]=ink
    image[y:y+h,x]=image[y:y+h,x+w-1]=ink


def budget(pages):
    common=set()
    for x,y,w,h in [(33,172,137,5),(180,24,5,144),(201,153,95,5),(32,192,160,8)]:
        common|={(tx,ty) for ty in range(y//8,(y+h+7)//8) for tx in range(x//8,(x+w+7)//8)}
    mutable=dynamic=0
    for x,y,w,h,names in pages:
        # Count each mutable cell as a unique pattern, even for legal names
        # deliberately chosen to avoid sharing. This also covers the map art
        # beneath any UI cell, regardless of terrain/picker content.
        outside=sum(not(x<=tx<x+w and y<=ty<y+h) for tx,ty in common)
        count=sum(n==65535 for n in names)+outside
        mutable=max(mutable,count)
        dynamic=max(dynamic,count+len({n for n in names if n<0x8000}))
    return {'mutable_pattern_bound':mutable,'dynamic_pattern_bound':dynamic,'prepared_dialog_pages':len(pages)}

def bake(fontrows,advances,art_count,ui_patterns,base_canvas,labels,preset_labels):
    options_layout={key:int(value) for key,value in re.findall(
        r'^#define UI_OPTIONS_(\w+) (\d+)$', (ROOT/'src/ui_options_layout.h').read_text(), re.M)}
    pages=[];bases={};atlas=[];ids={};resident={p:(art_count+i)|0x6000 for i,p in enumerate(ui_patterns)}
    resident[bytes(64)]=0
    def page(name,variant):
        if name not in bases:bases[name]=len(pages)
        canvas=np.zeros((224,320),np.uint8);opaque=np.zeros((224,320),bool);mutable=[]
        def fill(x,y,w,h,c):canvas[y:y+h,x:x+w]=c;opaque[y:y+h,x:x+w]=True
        def text(s,x,y,c,font=0):
            for ch in s:
                for row,bits in enumerate(fontrows[font][ord(ch)]):
                    for col in range(8):
                        if bits&(128>>col):fill(x+col,y+row,1,1,c)
                x+=advances[font][ord(ch)]
        def panel(x,y,w,h,title):
            left,top=x//8*8,y//8*8
            outer_w,outer_h=(x+w+7)//8*8-left,(y+h+7)//8*8-top
            fill(left,top,outer_w,outer_h,0)
            bx,by,bw,bh=left+4,top+4,outer_w-7,outer_h-7
            fill(bx,by,bw,1,4);fill(bx,by+bh-1,bw,1,4)
            fill(bx,by,1,bh,4);fill(bx+bw-1,by,1,bh,4);text(title,x+8,y+8,15)
            return x,y,w,h
        def variable(x,y,w,h=8):mutable.append((x,y,w,h))
        footer_inset=options_layout['FOOTER_INSET']
        footer_second=options_layout['FOOTER_SECOND_X']
        footer_pitch=options_layout['FOOTER_PITCH']
        row_pitch=options_layout['ROW']
        if name in ('HORIZON','TERRAIN'):
            terrain=name=='TERRAIN'
            box=panel(80,48,160,104,'Select Terrain' if terrain else 'Select Horizon')
            choices=preset_labels if terrain else ['Desert','Tropical','Alpine','City','Country']
            assert 75+(len(choices)-1)*row_pitch+8<=152-footer_inset, name
            for i,s in enumerate(choices):
                y=75+i*row_pitch
                if i==variant:fill(88,y-1,144,10,15)
                text(s,92,y,0 if i==variant else 15)
            text('A: Set',88,152-footer_inset,15,1)
            text('B: Cancel',88+footer_second,152-footer_inset,15,1)
        elif name in ['LOAD','SLOTS']:
            box=panel(52,32,216,160,'Load Track' if name=='LOAD' else 'Save Track')
            text('8 track slots / 1 replay reserved',60,54,7,1);fill(58,65,204,1,4)
            for i in range(8):
                y=71+i*12
                if i==variant:fill(60,y-1,200,10,15)
                text(f'{i+1:02}',64,y,0 if i==variant else 15,1)
                variable(88,y,72);variable(210,y,48)
            footer_y=192-footer_inset
            primary_y=footer_y-footer_pitch
            if name=='SLOTS':text('A: Save',60,primary_y,15,1)
            else:variable(60,primary_y,200)
            text('B: Cancel',60,footer_y,15,1)
            text('C: Delete',60+footer_second,footer_y,7,1)
        elif name=='NAME':
            caret,valid=divmod(variant,2);box=panel(52,54,216,104,'Name Track')
            text('Track slot',60,77,7,1);variable(111,77,16)
            for i in range(8):
                x=72+i*22;fill(x,98,20,18,15 if i==caret else 7);variable(x,103,20)
                if i==caret:
                    for k in range(3):fill(x+9-k,93+k,k*2+1,1,15);fill(x+9-k,120-k,k*2+1,1,15)
            footer_y=160-footer_inset
            text('A: Next   C: Space',60,footer_y-footer_pitch,7,1)
            text('Start: Save   B: Cancel' if valid else 'Start: Name required   B: Cancel',60,footer_y,15,1)
        elif name in ['REPLACE','DELETE']:
            deleting=name=='DELETE'
            bottom=136 if deleting else 144
            box=panel(52,64,216,bottom-64,'Delete Track?' if deleting else 'Replace Track?')
            text('Slot',60,88,15,1);variable(83,88,16);variable(104,88,72)
            if not deleting:text('with',60,99,15,1);variable(85,99,72)
            variable(60,99 if deleting else 110,200)
            text('A: Delete' if deleting else 'A: Replace',60,bottom-footer_inset,15,1)
            text('B: Cancel',60+footer_second,bottom-footer_inset,15,1)
        elif name=='CHANGED':
            box=panel(48,72,224,72,'Track has been changed')
            for i,s in enumerate(['Save First','Discard']):
                y=95+i*row_pitch
                if i==variant:fill(60,y-1,200,10,15)
                text(s,60,y,0 if i==variant else 15)
            text('A: Select',60,144-footer_inset,15,1)
            text('B: Cancel',60+footer_second,144-footer_inset,15,1)
        elif name=='UNSAVED':
            left,top,w,h=box=(64,72,options_layout['PANEL_WIDTH'],72)
            x=left+options_layout['TEXT_X']
            fill(left,top,w,h,0)
            dialog_outline(canvas,left+4,top+4,w-7,h-7,4)
            text('Track not saved',x,top+options_layout['TITLE_Y'],15)
            for i,s in enumerate(['Save First','Leave unsaved']):
                y=top+options_layout['FIRST_Y']+i*row_pitch
                if i==variant:fill(x,y,sum(advances[0][ord(ch)] for ch in s),8,15)
                text(s,x,y,0 if i==variant else 15)
            text('A: Select',x,top+h-footer_inset,15,1)
            text('B: Cancel',x+footer_second,top+h-footer_inset,15,1)
        elif name=='MESSAGE':
            box=panel(48,80,224,64,'')
            variable(56,88,208);variable(56,108,208)
            text('A / B: Close',56,144-footer_inset,15,1)
        else:
            assert name=='HELP';box=panel(48,56,224,128,'Controls')
            lines=['Port 1: Pad   Port 2: Sega / Mega Mouse','A / Left: Place   B / Right: Erase','C: Map / Picker / Buttons','Picker bottom: Left/Right changes page','Terrain follows the last piece page','Start: Done']
            for i,s in enumerate(lines):text(s,56,84+i*13,15,1)
            text('A / B: Close',56,184-footer_inset,15,1)
        for x,y,w,h in mutable:opaque[y:y+h,x:x+w]=False
        x,y,w,h=box;left,top=x//8,y//8;right,bottom=(x+w+7)//8,(y+h+7)//8;names=[]
        for ty in range(top,bottom):
            for tx in range(left,right):
                if not opaque[ty*8:ty*8+8,tx*8:tx*8+8].all():names.append(65535);continue
                p=canvas[ty*8:ty*8+8,tx*8:tx*8+8].tobytes()
                if p in resident:names.append(0x8000|resident[p]);continue
                if p not in ids:ids[p]=len(atlas);atlas.append(p)
                names.append(ids[p])
        pages.append((left,top,right-left,bottom-top,names))
    for name,count in [('HORIZON',5),('LOAD',8),('SLOTS',8),('NAME',16),('REPLACE',1),('DELETE',1),('CHANGED',2),('MESSAGE',1),('HELP',1),('UNSAVED',2),('TERRAIN',len(preset_labels))]:
        for variant in range(count):page(name,variant)
    def prepared(name,box,canvas):
        if name not in bases:bases[name]=len(pages)
        x,y,w,h=box;left,top=x//8,y//8;right,bottom=(x+w+7)//8,(y+h+7)//8;names=[]
        for ty in range(top,bottom):
            for tx in range(left,right):
                p=canvas[ty*8:ty*8+8,tx*8:tx*8+8].tobytes()
                if p in resident:names.append(0x8000|resident[p]);continue
                if p not in ids:ids[p]=len(atlas);atlas.append(p)
                names.append(ids[p])
        pages.append((left,top,right-left,bottom-top,names))
    for name,x,y,w,h,total,count in [('HSCROLL',33,172,137,5,30,22),('VSCROLL',180,24,5,144,30,22),('PICKERPAGE',201,153,95,5,11,11)]:
        for at in range(count):
            image=base_canvas.copy();image[y:y+h,x:x+w]=0;length=max(w,h);visible=1 if name=='PICKERPAGE' else 9
            start,end=length*at//total,length*(at+visible)//total
            if w>h:image[y:y+h,x+start:x+end]=15
            else:image[y+start:y+end,x:x+w]=15
            prepared(name,(x,y,w+1 if name=='PICKERPAGE' else w,h),image)
    for at in range(11):
        image=base_canvas.copy();image[153:158,201:296]=0;image[153:158,201+95*at//11:201+95*(at+1)//11]=15
        image[152,201:297]^=12;image[157,201:297]^=12
        image[153:157,201]^=12;image[153:157,296]^=12
        prepared('PICKERSELECT',(201,152,96,6),image)
    status=labels+['Terrain','Piece crosses map edge','Cannot place on water','Road must match slope','Cannot place on corner']
    for label in status:
        image=base_canvas.copy();image[192:200,32:192]=0;font=0 if sum(advances[0][ord(c)] for c in label)<=160 else 1;x=32
        for ch in label:
            for row,bits in enumerate(fontrows[font][ord(ch)]):
                for col in range(8):
                    if bits&(128>>col):image[192+row,x+col]=15
            x+=advances[font][ord(ch)]
        prepared('STATUS',(32,192,160,8),image)
    for x,y,w,h in [(201,160,94,12),(201,174,46,12),(249,174,46,12),(201,188,46,12),(198,24,100,20),(249,188,46,12)]:
        image=base_canvas.copy();image[y,x:x+w]=image[y+h-1,x:x+w]=15;image[y:y+h,x]=image[y:y+h,x+w-1]=15
        prepared('BUTTON',(x,y,w,h),image)
    # The H40 flat-dialog theme uses opaque black (14) over a blue backdrop.
    # Version glyphs, active-row ink and named slots remain runtime patches.
    manage_canvas = None
    manage_top=options_layout['MANAGE_TOP']
    manage_first=manage_top+options_layout['MANAGE_FIRST_ROW']+1
    manage_shift=manage_first-71
    assert manage_shift%8==0
    for name in ('OPTIONS', 'MANAGE'):
        image=np.zeros((224,320),np.uint8)
        def caption(value,x,y,ink,font=0,target=None):
            if target is None:
                target=image
            for char in value:
                for row,bits in enumerate(fontrows[font][ord(char)]):
                    for col in range(8):
                        if bits&(128>>col):target[y+row,x+col]=ink
                x+=advances[font][ord(char)]
        title='Stunts SVP'
        x=(320-sum(advances[0][ord(c)] for c in title))//2
        caption(title,x+1,19,14)
        caption(title,x,18,15)
        if name=='OPTIONS':
            height=options_layout['PADDING']+3*options_layout['ROW']+10
            top=(224-height)//2
            x,y,w,h,border=68,top+4,185,height-7,4
            image[top:top+height,64:256]=14
            caption('Options',72,top+options_layout['TITLE_Y'],15)
            footer_y=top+height-options_layout['FOOTER_INSET']
            caption('A: Select',72,footer_y,15,1)
            caption('B: Done',72+options_layout['FOOTER_SECOND_X'],footer_y,15,1)
            for i,label in enumerate(('Track Management','View Saved Replay','Reset High Scores')):
                row=top+options_layout['FIRST_Y']+options_layout['ROW']*i
                width=sum(advances[0][ord(c)] for c in label)
                image[row:row+8,72:72+width]=12 if i&1 else 13
                caption(label,72,row,11 if i&1 else 15)
        else:
            height=options_layout['MANAGE_HEIGHT']
            bottom=manage_top+height
            x,y,w,h,border=52,manage_top+4,217,height-7,4
            image[manage_top:bottom,48:272]=14
            caption('Track Management',60,manage_top+8,15)
            image[manage_top+24,58:262]=4
            for i in range(8):
                row=manage_first+i*12
                image[row-1:row+9,60:260]=12 if i&1 else 13
                caption(f'{i+1:02}',64,row,11 if i&1 else 15,1)
                caption('Empty',88,row,6 if i&1 else 7)
            footer_y=bottom-options_layout['FOOTER_INSET']
            caption('A: Delete',60,footer_y,7,1)
            caption('B: Back',60+options_layout['FOOTER_SECOND_X'],footer_y,15,1)
        dialog_outline(image,x,y,w,h,border)
        assert not np.isin(image,(2,3)).any(), 'Options must reserve its cursor inks'
        if name == 'MANAGE':
            manage_canvas = image.copy()
        prepared(name,(0,16,320,176),image)
        # Both title and version may occupy pixels in the y=24 tile row.
        _,_,_,_,names=pages[-1]
        names[40:120]=[65535]*80
    glyphs=[];alphabet=' ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    for column in range(8):
        contexts=[]
        for context in range(4):
            characters=[];caret=column if context==0 else column-1 if context==1 else column+1 if context==2 else -2
            for ch in alphabet:
                image=np.zeros((224,320),np.uint8)
                for i in range(8):image[98:116,72+i*22:92+i*22]=15 if i==caret else 7
                gx=72+column*22+(20-advances[0][ord(ch)])//2
                for row,bits in enumerate(fontrows[0][ord(ch)]):
                    for col in range(8):
                        if bits&(128>>col):image[103+row,gx+col]=0
                x0=(72+column*22)//8;x1=(92+column*22+7)//8;names=[]
                for y in range(12,14):
                    for x in range(x0,x1):
                        p=image[y*8:y*8+8,x*8:x*8+8].tobytes()
                        if p in resident:names.append(0x8000|resident[p]);continue
                        if p not in ids:ids[p]=len(atlas);atlas.append(p)
                        names.append(ids[p])
                characters.append(names+[0]*(8-len(names)))
            contexts.append(characters)
        glyphs.append(contexts)
    # Slot labels and their highlight backgrounds are immutable. Keep only
    # user-supplied saved names for runtime composition.
    slot_templates=[]
    for slot in range(8):
        states=[];sy=70+slot*12;top=sy//8;bottom=(sy+10+7)//8
        for state in range(3):
            selections=[]
            for selected in range(2):
                image=np.zeros((224,320),np.uint8);image[65,58:262]=4
                if selected:image[sy:sy+10,60:260]=15
                def label(value,x,font,ink):
                    for ch in value:
                        for row,bits in enumerate(fontrows[font][ord(ch)]):
                            for col in range(8):
                                if bits&(128>>col):image[sy+1+row,x+col]=ink
                        x+=advances[font][ord(ch)]
                label(f'{slot+1:02}',64,1,0 if selected else 15)
                if state<2:label('Damaged' if state else 'Empty',88,0,0 if selected else 15 if state else 7)
                else:label('Saved',210,1,0 if selected else 15)
                names=[]
                for ty in range(top,bottom):
                    for tx in range(7,33):
                        p=image[ty*8:ty*8+8,tx*8:tx*8+8].tobytes()
                        if p in resident:names.append(0x8000|resident[p]);continue
                        if p not in ids:ids[p]=len(atlas);atlas.append(p)
                        names.append(ids[p])
                selections.append(names+[0]*(78-len(names)))
            states.append(selections)
        slot_templates.append(states)
    for hint in ('Load', 'Unavailable'):
        image=np.zeros((224,320),np.uint8)
        footer_y=192-options_layout['FOOTER_INSET']
        caption(f'A: {hint}',60,footer_y-options_layout['FOOTER_PITCH'],15 if hint=='Load' else 7,1)
        caption('B: Cancel',60,footer_y,15,1)
        caption('C: Delete',60+options_layout['FOOTER_SECOND_X'],footer_y,7,1)
        prepared('LOAD_HINT',(56,168,208,16),image)

    def tile_token(pixels):
        if pixels in resident:
            return 0x8000 | resident[pixels]
        if pixels not in ids:
            ids[pixels]=len(atlas)
            atlas.append(pixels)
        return ids[pixels]

    def tile_pixels(token):
        if token == 0x8000:
            return bytes(64)
        if token & 0x8000:
            return ui_patterns[(token&2047)-art_count]
        return atlas[token]

    # A physical tile row can touch at most two consecutive slots. Bake the
    # fixed part of each state combination, with either highlight or neither.
    # User-supplied names are the only ink missing from these strips.
    editor_rows=[]; manager_rows=[]
    for ty in range(8,21):
        y=ty*8
        slots=[i for i in range(8) if y<79+i*12 and y+8>71+i*12]
        assert 1<=len(slots)<=2
        editor_band=[]; manager_band=[]
        for first in range(3):
            for second in range(3):
                states=(first,second)[:len(slots)]
                neutral=np.zeros((8,208),np.uint8)
                managed=manage_canvas.copy()
                for slot,state in zip(slots,states):
                    index=ty-(70+slot*12)//8
                    tokens=slot_templates[slot][state][0][index*26:(index+1)*26]
                    neutral|=np.concatenate([np.frombuffer(tile_pixels(token),np.uint8).reshape(8,8)
                                             for token in tokens],axis=1)
                    if state:
                        top=manage_first+12*slot
                        managed[top:top+8,88:160]=12 if slot&1 else 13
                        if state==1:
                            caption('Damaged',88,top,11 if slot&1 else 15,0,managed)
                        else:
                            caption('Saved',210,top,11 if slot&1 else 15,1,managed)
                modes=[]
                for choice in (None,slots[0],slots[-1]):
                    selected=neutral.copy()
                    if choice is not None:
                        top=70+choice*12
                        span=selected[max(0,top-y):min(8,top+10-y),4:204]
                        span[:]=np.where(span,0,15)
                        if states[slots.index(choice)]==2:
                            for row,bits in enumerate(fontrows[0][ord('X')]):
                                line=top+1+row-y
                                if 0<=line<8:
                                    for col in range(8):
                                        if bits&(128>>col):
                                            selected[line,248-56+col]=4
                    modes.append([tile_token(selected[:,x:x+8].tobytes()) for x in range(0,208,8)])
                editor_band.append(modes)
                managed_y=y+manage_shift
                manager_band.append([tile_token(managed[managed_y:managed_y+8,x:x+8].tobytes()) for x in range(56,264,8)])
        editor_rows.append(editor_band)
        manager_rows.append(manager_band)
    return atlas,pages,bases,glyphs,editor_rows,manager_rows
