"""Exact batch-report, descriptor and matrix acceleration for the playable game."""
import json
import re
import struct
import subprocess
from project_paths import ROOT


def change(text, old, new):
    assert text.count(old) == 1, ('Renderer context changed', old)
    return text.replace(old, new)


REPORTS = '''/* Reports are immutable after the batch reply. Merge each GPU report
   exactly once, before preparing any CPU fallbacks. Preserve the original
   saturating-overflow failure and the previous span count on overflow. */
u16 recovery_first,recovery_fallback[32];
void recovery_reports(RenderStats *stats) {
    const volatile u16 *d=(const volatile u16*)0x317400;
    u16 faces=stats->input_faces,commands=stats->commands,rejected=stats->rejected;
    u16 backfaces=stats->backfaces,polygons_count=stats->polygons,spans=stats->spans;
    recovery_first=batch_first;
    for(u16 i=0;i<batch_count;i++,d+=BATCH_WORDS) {
        u16 f=d[6],n=d[35];recovery_fallback[i]=n;
        if(n>f)svp_error=1;
        faces+=f;commands+=d[34];rejected+=d[36];backfaces+=d[37];polygons_count+=d[38];
        u16 amount=d[39],old=spans;spans+=amount;
        if(spans<old){stats->overflow=1;spans=old;}
        svp_error|=d[40];
    }
    stats->input_faces=faces;stats->commands=commands;stats->rejected=rejected;
    stats->backfaces=backfaces;stats->polygons=polygons_count;stats->spans=spans;
}
'''

CAMERA_EPOCH = '''
    /* Only matrix outputs/reports change on the DSP. Camera input words stay
       intact across batches. Epochs also cover previously unused slots and
       CPU reset; wrap explicitly invalidates every slot before epoch one. */
    if(!recovery_camera_valid || recovery_camera_yaw!=camera->yaw || recovery_camera_pitch!=camera->pitch || recovery_camera_roll!=camera->roll) {
        if(!++recovery_camera_epoch) {
            for(u16 i=0;i<BATCH_MAX;i++)descriptor_cache[i].camera_epoch=0;
            recovery_camera_epoch=1;
        }
        recovery_camera_yaw=camera->yaw;recovery_camera_pitch=camera->pitch;recovery_camera_roll=camera->roll;recovery_camera_valid=1;
    }
'''


def backend(text):
    text=change(text,'u16 svp_batch_select(',REPORTS+'\nu16 svp_batch_select(')
    start=text.index('    stats->input_faces += d[6];',text.index('u16 svp_batch_select('))
    end=text.index('    const volatile u16 *indices',start)
    text=text[:start]+'    (void)stats; /* Already merged by recovery_reports. */\n'+text[end:]
    text=change(text,'typedef struct { const Mesh *mesh; u16 scratch; } DescriptorCache;',
                'typedef struct { const Mesh *mesh; u16 scratch,camera_epoch; } DescriptorCache;')
    text=change(text,'static DescriptorCache descriptor_cache[BATCH_MAX];',
                'static DescriptorCache descriptor_cache[BATCH_MAX];\n'
                'static u16 recovery_camera_epoch,recovery_camera_valid;\n'
                'static u16 recovery_camera_yaw,recovery_camera_pitch,recovery_camera_roll;')
    text=change(text,'    batch_first = first;','    batch_first = first;'+CAMERA_EPOCH)
    return change(text,'''        d[17] = camera->yaw;
        d[18] = camera->pitch;
        d[19] = camera->roll;''','''        if(cached->camera_epoch!=recovery_camera_epoch) {
            d[17]=camera->yaw;d[18]=camera->pitch;d[19]=camera->roll;
            cached->camera_epoch=recovery_camera_epoch;
        }''')


def geometry(text):
    at=text.index('void geometry_render(')
    text=text[:at]+'''#ifdef SVP_GEOMETRY
extern u16 recovery_first,recovery_fallback[32];
extern void recovery_reports(RenderStats *);
#endif
'''+text[at:]
    start=text.index('        const Instance *o = objects + k;',text.index('void geometry_render('))
    end=text.index('#else\n        PROFILE(20);',start)
    original=text[start:end];at=original.index('#ifdef SVP_GEOMETRY')
    validation=original[:at];batch=original[at:]
    batch=change(batch,'            PROFILE(21);','            recovery_reports(stats);\n            PROFILE(21);')
    at=batch.index('        face_count = svp_batch_select')
    body=batch[:at]+'''        if (svp_error) {stats->overflow=1;return;}
        /* svp_batch already validated every object. GPU-only objects need
           neither a second descriptor parse nor CPU polygon preparation. */
        if (!recovery_fallback[k-recovery_first]) continue;
#endif
'''+validation+'#ifdef SVP_GEOMETRY\n'+batch[at:]
    return text[:start]+body+text[end:]


def matrix(text):
    constants='''    ld a, 0000
    ld B[02], a
    ld a, 4000
    ld B[03], a
    ld a, 0100
    ld B[04], a
'''
    text=change(text,constants,'')
    text=change(text,'matrix_next:\n','''matrix_entry:
    ld st, 0060
    ld ext7, 0000
'''+constants+'''    ld a, 0000
    ld B[33], a
matrix_next:
''')
    key='''    ld r4, 33
    ld a, (r4)
    cmpi 00
    bra z=1, @camera_refresh
    ld r4, 17
    ld r5, 30
'''+('    ld a, (r4+)\n    cmp a, (r5+)\n    bra z=0, @camera_refresh\n'*3)+'''    bra always, @op_choose
camera_refresh:
    ld r4, 17
    ld r5, 30
'''+('    ld a, (r4+)\n    ld (r5+), a\n'*3)+'''    ld a, 0001
    ld B[33], a
    ld a, @common_program
program:'''
    text=change(text,'    ld a, @common_program\nprogram:',key)
    text=change(text,'    ld a, @flat_program\n    bra always, @program','    bra always, @flat_direct')
    direct='''flat_direct:
    ld r4, 13
    ld a, (r4)
    ld r4, 17
    sub a, (r4)
    andi a, 03ff
    ld B[26], a
    addi a, e000
    ld a, (a)
    ld B[28], a
    ld r4, 26
    ld a, (r4)
    addi a, 0100
    andi a, 03ff
    addi a, e000
    ld a, (a)
    ld B[27], a
'''
    for dest,kind,a,b in [(0x80,'copy',0x27,0),(0x81,'zero',0,0),(0x82,'copy',0x28,0),
                          (0x83,'multiply_neg',0x23,0x28),(0x84,'copy',0x22,0),
                          (0x85,'multiply',0x23,0x27),(0x86,'multiply_neg',0x22,0x28),
                          (0x87,'neg',0x23,0),(0x88,'multiply',0x22,0x27)]:
        if kind=='zero':direct+='    ld a, 0000\n'
        else:
            # NEG operates on all 32 accumulator bits. Clear AL before loading
            # the source word, exactly as the original op_neg handler does.
            if kind in ['neg','multiply_neg']:direct+='    ld ext7, 0000\n'
            direct+=f'    ld r4, {a:02x}\n    ld a, (r4)\n'
            if kind in ['neg','multiply_neg']:direct+='    mod always, neg\n'
            if kind.startswith('multiply'):
                direct+=f'    ld x, a\n    ld r4, {b:02x}\n    ld y, (r4)\n    ld a, p\n    mod always, shl\n'
        direct+=f'    ld B[{dest:02x}], a\n'
    direct+='    ld a, @translation_program\n    bra always, @program\n'
    return change(text,'matrix_end:',direct+'\nmatrix_end:')


def prepare(directory):
    for name,transform in [('vehicle/svp_geometry.c',backend),('cockpit_geometry.c',geometry)]:
        p=directory/name;p.write_text(transform(p.read_text()))
    (directory/'render-recovery.json').write_text(json.dumps(dict(
        format='stunts-render-recovery-v1',bulk_gpu_reports=True,camera_descriptor_epochs=True,
        gpu_only_object_bypass=True,direct_flat_matrix=True,batch_camera_terms=True),indent=2)+'\n')


def direct_spinning_matrix(text, program):
    """Emit the existing general and translation expressions without dispatch."""
    destinations = {
        'general_program': 'fast_general',
        'translation_program': 'fast_translation',
    }
    handlers = {
        'tail': ['bra always, @fast_translation'],
        'scale_choose': ['bra always, @op_scale_choose'],
    }
    # Reuse the arithmetic bodies, including the accumulator-low clear in
    # op_neg and the original Q14 truncation points. Operands remain in B RAM.
    for name in ('neg', 'add', 'multiply', 'dot3'):
        body = text.split(f'op_{name}:\n', 1)[1]
        handlers[name] = body.split('    bra always, @save', 1)[0].strip().splitlines()
    lookup = text.split('lookup:\n', 1)[1].split('    bra always, @save', 1)[0].strip().splitlines()
    handlers['sin'] = ['ld a, (r5)', *lookup]
    handlers['cos'] = ['ld a, (r5)', 'addi a, 0100', *lookup]
    second = text.split('dot2_second:\n', 1)[1].split('    bra always, @save', 1)[0].strip().splitlines()
    for name, end in (('dot2', 'dot2_second:'), ('dot2_negative_first', '    bra always, @dot2_second')):
        handlers[name] = text.split(f'op_{name}:\n', 1)[1].split(end, 1)[0].strip().splitlines() + second

    labels = re.split(r'(?m)^(\w+_program):\n', program)
    tables = dict(zip(labels[1::2], labels[2::2]))
    direct = []
    for table, label in destinations.items():
        direct.append(label + ':')
        words = re.findall(r'(?m)^    dw (\S+)$', tables[table])
        assert len(words) % 4 == 0
        for i in range(0, len(words), 4):
            operator, dest, left, right = words[i:i+4]
            name = operator.removeprefix('@op_')
            if name in ('tail', 'scale_choose'):
                code = handlers[name]
            elif name == 'move':
                code = [f'ld r5, {left[-2:]}', 'ld a, (r5)', f'ld B[{dest[-2:]}], a']
            else:
                code = [f'ld r5, {left[-2:]}', f'ld r6, {right[-2:]}',
                        *handlers[name], f'ld B[{dest[-2:]}], a']
            direct.extend('    ' + line.strip() for line in code)
    text = change(text, '    ld a, @general_program\n    bra always, @program',
                  '    bra always, @fast_general')
    text = change(text, 'matrix_end:', '\n'.join(direct) + '\nmatrix_end:')
    # Keep the lookup and scale/roll bytecode addresses inside their existing
    # reserved ROM bank, with the obsolete general table removed.
    program = program.replace('general_program:\n' + tables['general_program'], '')
    return text, program



def studio_projection(code):
    """Apply the studio projection before clipping, with the existing divider."""
    header = (ROOT/'src/h40_intro_studio.h').read_text()
    roll, scale = (int(re.search(rf'^#define {name} (0x[0-9a-f]+)', header, re.M)[1], 16)
                   for name in ('STUDIO_ASPECT_ROLL', 'STUDIO_ASPECT_X_Q14'))
    code = change(code, 'op_roll_choose:\n    ld r4, 19\n    ld a, (r4)\n',
                  f'op_roll_choose:\n    ld r4, 19\n    ld a, (r4)\n'
                  f'    cmpi a, {roll:04x}\n    bra z=1, @studio_aspect\n')
    # Scale the camera-space X row and its translation. Y, depth, and both
    # reciprocal tables then follow the regular transform and clipping path.
    x_row = [f'    ld y, {scale:04x}']
    for word in (0x80, 0x81, 0x82, 0x89):
        x_row.extend([f'    ld r5, {word:02x}', '    ld x, (r5)', '    ld a, p',
                      '    mod always, shl', '    ld (r5), a'])
    code = change(code, 'matrix_end:', 'studio_aspect:\n' + '\n'.join(x_row) +
                  '\n    bra always, @op_store\nmatrix_end:')
    return code

def install(rom,directory,*,spinning_fast=False):
    from matrix_program import source as program
    from overlay_loader import LENGTH_TABLE_WORD
    directory.mkdir(parents=True,exist_ok=True)
    code=matrix((ROOT/'src/svp/matrix.svp').read_text())
    tables=program()
    if spinning_fast:
        code,tables=direct_spinning_matrix(code,tables)
        code=studio_projection(code)
    source=code+'\norg e400\n'+tables
    src=directory/'matrix.svp';dest=directory/'matrix.bin';src.write_text(source)
    result=subprocess.run([ROOT/'.cache/tooling/ssp16asm/release/ssp16asm',src,dest],cwd=ROOT,
                          text=True,capture_output=True,check=True)
    assert 'Application error'not in result.stdout,result.stdout
    symbols={k:int(v,16)for k,v in re.findall(r'(?m)^(\w+) -> ([0-9A-Fa-f]+)$',result.stdout)}
    words=symbols['matrix_end'];blob=dest.read_bytes()
    assert words<=1024 and len(blob)<=0x1d000
    rom[0x1b800:0x1c000]=blob[:2048].ljust(2048,b'\0')
    rom[0x1c800:0x1d000]=blob[0x1c800:].ljust(2048,b'\0')
    struct.pack_into('>H',rom,LENGTH_TABLE_WORD*2+8,words)
    return dict(matrix_words=words,symbols=symbols,additional_iram_overlay=False,
                matrix_scratch_words=[0x30,0x34],additional_svp_dram_bytes=0)
