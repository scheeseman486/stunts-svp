/* H40 preview owns both course banks while its menu is active. The CPU walks
   the DOS cell order and emits clipped runs; the shared SSP UI raster writes
   them directly into 4bpp tile order. No captured course pixels enter ROM. */
#include "ui_scrollbar.h"

#define TP_COURSE_BYTES 19200U
#define TP_COURSE_WORDS (TP_COURSE_BYTES/2)
#define TP_BACK_WORD 0x3000
#define TP_SKY_WORD 0x4000
#define TP_CURSOR_TILE 2016
#define TP_CORNER_TILE 2020
#define TP_DLG_COLS (TP_DLG_W/8)
#define TP_EMPTY 0x04b0
#define TP_WHITE 2
#define TP_BLACK 14
#define TP_RED 13
#define TP_HEIGHT 120
#define TP_LIST_EVEN_PAPER 6
#define TP_LIST_ODD_PAPER 9
#define TP_NO_FOCUS 65535U
#define TP_HEADER_ROW 2
#define TP_HEADER_ROWS 5
#define TP_HEADER_ATLAS 0x1000
#define TP_DIALOG_UPLOAD 0x2000
#define TP_DIALOG_INK 0x4200
#define TP_DIALOG_FULL_MAP 0x5000
/* The widest eight-character name covers nine tiles. The fixed Slot 1–8
   labels fit in six tiles, including the trailing edge of the last digit. */
#define TP_NAME_LEFT (64-TP_DLG_X)
#define TP_NAME_COLS 9
#define TP_SLOT_LEFT (TP_LIST_RIGHT-TP_DLG_X-48)
#define TP_SLOT_COLS 6

static u16 tp_vram(u16 bank){return bank?TP_COURSE_BYTES:0;}
static u16 tp_names_vram(u16 bank){return bank?0xc000:0xa000;}
static u16 tp_sky_vram(u16 bank){return bank?0xd000:0xb000;}
static u16 tp_at(u16 x,u16 y,u16 cols){return (y/8)*cols*16+x/8*16+(y&7)*2+((x&4)!=0);}

static void tp_span(s16 y,s16 left,s16 right,u16 cols,u16 ink){
    static const u16 low[]={0xffff,0x0fff,0x00ff,0x000f};
    static const u16 high[]={0xffff,0xf000,0xff00,0xfff0};
    if(right<=left)return;
    u16 at=tp_at(left,y,cols),a=left&3,b=right&3;
    if((left>>2)==((right-1)>>2)){
        u16 mask=low[a]&high[b];job(0,at,1,0,~mask,ink&mask);return;
    }
    if(a){job(0,at,1,0,~low[a],ink&low[a]);left=(left+3)&~3;}
    if((right&~3)>left)job(2,tp_at(left,y,cols),((right&~3)-left)/4,1,0,ink);
    if(b)job(0,tp_at(right&~3,y,cols),1,0,~high[b],ink&high[b]);
}
/* A paired 16-line tile row uses the same +1/+31 cell increment as
   gameplay. Keep the last eight lines compact so the bank is still 600 tiles. */
static void tp_course_span(s16 y,s16 left,s16 right,u16 ink){
    static const u16 l[]={0xffff,0x0fff,0x00ff,0x000f};
    static const u16 r[]={0xffff,0xf000,0xff00,0xfff0};
    if(right<=left)return;
    if(y>=112){tp_span(y,left,right,40,ink);return;}
    u16 first=left>>2,last=(right-1)>>2,count=last-first+1;
    u16 at=(y>>4)*1280+((y&15)<<1)+(first>>1)*32+(first&1);
    u16 a=ink&l[left&3],b=ink&r[right&3];
    job(12,at,count,count==1?a&b:a,ink,b);
}
static void tp_text_font(const char *s,u16 x,u16 y,u16 cols,u16 color,u16 font){
    for(;*s;s++){
        u16 code=(u8)*s,at=x&3;
        const u8 *glyph=editor_glyph(font,code);
        for(u16 j=0;j<8;j++){
            u16 bits=glyph[j];
            if(bits)job(1,tp_at(x,y+j,cols),bits,0xf000>>(at*4),0,color*0x1111);
        }
        x+=editor_advances[font][code];
    }
}
static void tp_text(const char *s,u16 x,u16 y,u16 cols,u16 color){
    tp_text_font(s,x,y,cols,color,0);
}
static u16 tp_heading(const char *text,u16 y){
    u16 width=0;
    for(const char *p=text;*p;p++)width+=editor_advances[0][(u8)*p];
    u16 x=(320-width)/2;
    tp_text(text,x+1,y+1,40,TP_BLACK);
    tp_text(text,x,y,40,TP_WHITE);
    return x;
}
/* Fixed holes outside the course, the two sky pages, and the sprite table.
   The first hole starts beyond the immutable preview-button patterns. */
static const u16 tp_header_start[]={0x4b0+TP_CHROME_TILES,0xf000/32,0xdc00/32,TP_CORNER_TILE+1};
static const u16 tp_header_size[]={80-TP_CHROME_TILES,32,32,2048-(TP_CORNER_TILE+1)};
enum { TP_HEADER_SLICES=sizeof(tp_header_size)/sizeof(*tp_header_size),
       TP_HEADER_CAPACITY=80-TP_CHROME_TILES+32+32+2048-(TP_CORNER_TILE+1) };
static u16 tp_header_tile(u16 i){
    for(u16 slice=0;slice<TP_HEADER_SLICES;slice++){
        if(i<tp_header_size[slice])return tp_header_start[slice]+i;
        i-=tp_header_size[slice];
    }
    return TP_EMPTY;
}
static u16 tp_prepare_header(u16 id,const char *name,u16 *ticks){
    char title[12];u16 n=0;
    title[n++]='\'';
    for(u16 i=0;name&&name[i]&&i<8;i++)title[n++]=name[i];
    title[n++]='\'';title[n]=0;
    job(4,0,TP_HEADER_ROWS*40*16,1,0,0);
    u16 title_left=tp_heading(title,2);
    SaveScore score={0};
    if(editor_preview_best(id,&score)){
        char opponent[12],time[10];
        const char *car=menu_score_fields(&score,opponent,time);
        tp_heading("FASTEST TIME",14);
        tp_text_font(score.name,16,26,40,TP_BLACK,1);
        tp_text_font(car,120,26,40,TP_BLACK,1);
        tp_text_font(opponent,224,26,40,TP_BLACK,1);
        tp_text_font(time,272,26,40,TP_BLACK,1);
    }
    submit();
    u16 count=0;
    for(u16 y=0;y<TP_HEADER_ROWS;y++){
        for(u16 x=0;x<64;x++){
            u16 name=TP_EMPTY;
            if(x<40&&(score.ticks||(y<2&&x>=title_left/8&&x<(328-title_left)/8))){
                const volatile u16 *words=D+(y*40+x)*16;
                u16 or=0,hash=0;
                for(u16 i=0;i<16;i++){
                    u16 w=words[i];or|=w;hash=(hash<<5)-hash+w;
                }
                if(or){
                    u16 tile=0;
                    for(;tile<count;tile++){
                        if(U.zero_map[tile]!=hash)continue;
                        const volatile u16 *candidate=D+TP_HEADER_ATLAS+tile*16;
                        u16 i=0;
                        while(i<16&&candidate[i]==words[i])i++;
                        if(i==16)break;
                    }
                    if(tile==count){
                        if(count==TP_HEADER_CAPACITY)fail(31);
                        for(u16 i=0;i<16;i++)D[TP_HEADER_ATLAS+count*16+i]=words[i];
                        U.zero_map[count++]=hash;
                    }
                    name=0x6000|tp_header_tile(tile);
                }
            }
            U.ui_names[y*64+x]=name;
            if(!(x&15))service();
        }
    }
    *ticks=score.ticks;
    return count;
}
static void tp_upload_header(u16 count){
    u16 at=0;
    for(u16 slice=0;slice<TP_HEADER_SLICES&&at<count;slice++){
        u16 n=count-at;
        if(n>tp_header_size[slice])n=tp_header_size[slice];
        transfer(D+TP_HEADER_ATLAS+at*16,tp_header_start[slice]*32,n*32);
        at+=n;
    }
    transfer(U.ui_names,0xe000+TP_HEADER_ROW*128,TP_HEADER_ROWS*128);
}
static void tp_remember_header(void){
    for(u16 i=0;i<TP_HEADER_ROWS*64;i++)MUSIC_SHADOW[TP_HEADER_ROW*64+i]=U.ui_names[i];
}
static s16 tp_div(s32 numerator,s16 denominator){
    __asm__("divs.w %1,%0":"+d"(numerator):"dm"(denominator):"cc");
    return (s16)numerator;
}
static s16 tp_clip(s16 v,s16 max){return v<0?0:v>max?max:v;}
static void tp_face(const Face *f,const Point *points){
    Point p[6];
    u16 count=f->count;
    if(count<2||count>6)return;
    s16 top=TP_HEIGHT,bottom=0;
    for(u16 i=0;i<count;i++){
        p[i]=points[f->v[i]];
        if(p[i].x==-32768)return;
        if(p[i].y<top)top=p[i].y;
        if(p[i].y>bottom)bottom=p[i].y;
    }
    u16 color=f->material==101?4:f->material==102||f->material==103?7:f->color;
    if(!color)return;
    u16 ink=color<16?color*0x1111U:color*0x0101U;
    if(count==2){
        s16 x=p[0].x,y=p[0].y,dx=p[1].x-x,dy=p[1].y-y;
        s16 ax=dx<0?-dx:dx,ay=dy<0?-dy:dy,n=ax>ay?ax:ay,error=ax-ay;
        for(s16 i=0;i<=n;i++){
            if((u16)x<320&&(u16)y<TP_HEIGHT)tp_course_span(y,x,x+1,ink);
            s16 twice=error*2;if(twice>-ay){error-=ay;x+=dx<0?-1:1;}
            if(twice<ax){error+=ax;y+=dy<0?-1:1;}
        }
        return;
    }
    s32 cross=(s32)(p[1].x-p[0].x)*(p[2].y-p[0].y)-(s32)(p[1].y-p[0].y)*(p[2].x-p[0].x);
    if(!(f->flags&1)&&cross<=0)return;
    top=tp_clip(top,TP_HEIGHT);bottom=tp_clip(bottom,TP_HEIGHT);
    /* Store edge steps once, then touch each scanline in the clipped bounds. */
    s16 *left=(s16*)U.zero_map+512,*right=left+TP_HEIGHT;
    for(s16 y=top;y<bottom;y++){left[y]=320;right[y]=0;}
    for(u16 i=0;i<count;i++){
        Point a=p[i],b=p[i+1==count?0:i+1];
        if(a.y>b.y){Point t=a;a=b;b=t;}
        if(a.y==b.y)continue;
        s16 y=tp_clip(a.y,TP_HEIGHT),end=tp_clip(b.y,TP_HEIGHT);
        if(y>=end)continue;
        s16 delta=b.x-a.x,dy=b.y-a.y;
        s32 step=(s32)delta*128;
        if(dy>1)step=step<-65536||step>65534?step/dy:tp_div(step,dy);
        s32 x=(s32)a.x*128+step*(y-a.y);
        for(;y<end;y++,x+=step){
            s16 px=tp_clip((x+127)>>7,320);
            if(px<left[y])left[y]=px;
            if(px>right[y])right[y]=px;
        }
    }
    for(s16 y=top;y<bottom;y++)
        tp_course_span(y,left[y],right[y],(f->flags&FACE_CHECKER)&&!(y&1)?(ink>>4)|(ink<<12):ink);
}
static void tp_mesh(const Mesh *m,s16 x,s16 y,s16 z,u16 yaw,u16 ordered){
    if(m->vertex_count>384||m->face_count>128)return;
    Point *points=(Point*)U.ui_names;
    s16 *depth=(s16*)U.zero_map;
    u16 *order=U.zero_map+384;
    u16 swap=yaw&256;
    s16 x_sign=-(yaw>>9),z_sign=-(((yaw+256)>>9)&1);
    /* Preview terrain and objects have cardinal orientations. The camera
       retains the DOS elevation of 147 angular units and FOV (192,120). */
    for(u16 i=0;i<m->vertex_count;i++){
        Vec3 v=m->vertices[i];
        s16 vx=swap?v.z:v.x,vz=swap?v.x:v.z;
        s16 a=((vx^x_sign)-x_sign+x-15360)/2;
        s16 b=(v.y+y-20200)/2;
        s16 c=((vz^z_sign)-z_sign+z+2800)/2;
        s16 height=q14(b,10159)+q14(c,12854);
        s16 d=q14(c,10159)-q14(b,12854);
        depth[i]=d;
        points[i]=(Point){d>512?160+tp_div((s32)192*a,d):-32768,
                          d>512?48-tp_div((s32)120*height,d):0};
    }
    for(u16 i=0;i<m->face_count;i++){
        u16 pos=i;
        if(!ordered){
            s16 d=depth[m->faces[i].depth_vertex];
            while(pos&&depth[m->faces[order[pos-1]].depth_vertex]<d){order[pos]=order[pos-1];pos--;}
        }
        order[pos]=i;
    }
    for(u16 i=0;i<m->face_count;i++)tp_face(m->faces+order[i],points);
}
static u16 tp_preview_interrupted(void){
    return U.quit||U.tp.popup||U.tp.next!=TP_NO_FOCUS;
}
static void tp_render(const u8 *raw){
    job(4,0,TP_COURSE_WORDS,1,0,0xaaaa);
    T[46]=0;
    for(u16 row=0;row<30&&!tp_preview_interrupted();row++){
        for(u16 col=0;col<30&&!tp_preview_interrupted();col++)h40_preview_cell(raw,col,row,tp_mesh);
        service();T[46]=row+1;
    }
    if(tp_preview_interrupted())U.jobs=0;
    else submit();
}
static void tp_sky(u16 theme,u16 bank,u16 course){
    if(theme>=5)theme=0;
    const u16 *pixels=h40_preview_sky(theme);
    u16 count=0,base=tp_sky_vram(bank)/32;
    for(u16 i=0;i<160;i++)U.zero_map[i]=65535;
    for(u16 y=0;y<32;y++)for(u16 x=0;x<64;x++){
        u16 at=y*64+x,name=TP_EMPTY;
        if(x<40&&y<28){
            if(course&&y>=8&&y<23){
                u16 line=y-8,tile=line==14?560+x:(line/2)*80+x*2+(line&1);
                name=0x2000|(tp_vram(bank)/32+tile);
            }
            else{
                u16 old=y<4?0:y<8?track_sky_tiles[theme][(y-4)*40+x]:1;
                if(old>=160)old=0;
                u16 tile=U.zero_map[old];
                if(tile==65535){
                    if(count>=96)fail(30);
                    tile=U.zero_map[old]=count++;
                    for(u16 i=0;i<16;i++)D[TP_SKY_WORD+tile*16+i]=pixels[old*16+i];
                }
                name=base+tile;
            }
        }
        D[TP_BACK_WORD+at]=name;
        if(!(x&31))service();
    }
    U.tp.sky=count;
}
static void tp_dma(const volatile u16 *p,u16 dst,u16 bytes){
    if(U.loading){black_dma(p,dst,bytes);return;}
    while(bytes&&!U.quit&&(!U.tp.busy||!tp_preview_interrupted())){
        blank();
        if(U.tp.busy&&tp_preview_interrupted())return;
        if(blank_line()>240)continue;
        u16 n=bytes>2048?2048:bytes;
        transfer(p,dst,n);p+=n/2;dst+=n;bytes-=n;
    }
}
static void tp_initial_sky(u16 theme){
    if(theme>=5)theme=0;
    const u8 *tiles=tp_initial_tiles[theme];
    const u16 *pixels=h40_preview_sky(theme);
    U.tp.sky=*tiles++;
    decode(tp_initial_names[theme],D+TP_BACK_WORD,2048);
    volatile u32 *out=(volatile u32 *)(D+TP_SKY_WORD);
    for(u16 i=0;i<U.tp.sky;i++){
        const u32 *source=(const u32 *)(pixels+tiles[i]*16);
        for(u16 word=0;word<8;word++)*out++=*source++;
        if(!(i&7))service();
    }
}
static u16 tp_present(const u8 *raw){
    u16 bank=U.loading?0:1-U.tp.bank;
    tp_render(raw);
    if(tp_preview_interrupted())return 0;
    tp_sky(raw[900],bank,1);
    tp_dma(D,tp_vram(bank),TP_COURSE_BYTES);
    tp_dma(D+TP_SKY_WORD,tp_sky_vram(bank),U.tp.sky*32);
    tp_dma(D+TP_BACK_WORD,tp_names_vram(bank),4096);
    if(tp_preview_interrupted())return 0;
    do {blank();} while(!tp_preview_interrupted()&&blank_line()>238);
    if(tp_preview_interrupted())return 0;
    CTRL=0x8400|(tp_names_vram(bank)>>13);
    U.tp.bank=bank;T[47]++;
    return 1;
}
static void tp_waiting_vblank(void){
    if(U.loading)return;
    if(!U.tp.busy||U.tp.popup||U.quit)U.tp.waiting_ticks=0;
    else if(U.tp.waiting_ticks<12)U.tp.waiting_ticks++;
    u16 show=U.tp.waiting_ticks==12;
    if(show==U.tp.waiting_shown)return;
    for(u16 row=0;row<4;row++){
        address(0xe000+(12+row)*128+24);
        if(show)vdp_words(track_wait_names+row*16,16);
        else for(u16 i=0;i<16;i++)DATA=TP_EMPTY;
    }
    U.tp.waiting_shown=show;T[51]=show;
}
static s16 tp_name_order(const char *a,const char *b){
    while(*a&&*a==*b){a++;b++;}
    return (u8)*a-(u8)*b;
}
static void tp_directory(void){
    u16 selected;
    U.tp.total=editor_preview_directory(U.tp.entries,&selected,service);
    for(u16 i=1;i<U.tp.total;i++){
        PreviewTrackEntry e=U.tp.entries[i];u16 at=i;
        while(at&&tp_name_order(e.name,U.tp.entries[at-1].name)<0){
            U.tp.entries[at]=U.tp.entries[at-1];at--;
        }
        U.tp.entries[at]=e;
    }
    U.tp.current=selected;
}
enum {
    TP_DIALOG_TOP=TP_LIST_TOP-TP_DLG_Y,
    TP_LABEL_FIRST=(TP_DIALOG_TOP+2)/8,
    TP_LABEL_END=(TP_DIALOG_TOP+(TP_ROWS-1)*TP_PITCH+17)/8,
    TP_BAR_LEFT=TP_SCROLL_X-TP_DLG_X,
    TP_BAR_FIRST=TP_DIALOG_TOP/8,
    TP_BAR_END=(TP_DIALOG_TOP+TP_ROWS*TP_PITCH+7)/8,
    TP_BAR_COLS=(TP_BAR_LEFT+TP_SCROLL_WIDTH+7)/8-TP_BAR_LEFT/8,
    TP_SLOT_PREFIX_COLS=4,
    TP_SLOT_VARIANT_COLS=TP_SLOT_COLS-TP_SLOT_PREFIX_COLS,
    TP_SLOT_TILES=3*(TP_SLOT_PREFIX_COLS+SAVE_SLOTS*TP_SLOT_VARIANT_COLS),
    TP_DIALOG_MUTABLE_TILES=(TP_LABEL_END-TP_LABEL_FIRST)*TP_NAME_COLS+
                            (TP_BAR_END-TP_BAR_FIRST)*TP_BAR_COLS,
    TP_DIALOG_MAP_ROW=TP_DLG_Y/8+TP_BAR_FIRST,
    TP_DIALOG_MAP_ROWS=TP_BAR_END-TP_BAR_FIRST,
    TP_DIALOG_MAP_MAIN_ROWS=sizeof(U.ui_names)/128,
    TP_DIALOG_MUTABLE_BYTES=TP_DIALOG_MUTABLE_TILES*32
};
typedef char tp_dialog_scratch_fits[
    TP_DIALOG_MUTABLE_TILES==TP_BAKED_MUTABLE_TILES &&
    TP_DIALOG_UPLOAD+(TP_BAKED_MUTABLE_TILES+TP_BAKED_STATIC_TILES)*16<=TP_DIALOG_INK &&
    TP_DIALOG_INK+PREVIEW_TRACK_COUNT*TP_NAME_COLS*8<=TP_DIALOG_FULL_MAP &&
    TP_BAKED_STATIC_TILES>=TP_DIALOG_MUTABLE_TILES && TP_BAKED_STATIC_TILES<=2*TP_DIALOG_MUTABLE_TILES &&
    TP_DIALOG_FULL_MAP+TP_DLG_H*8<=0x5d00 &&
    TP_DIALOG_MAP_ROWS==TP_DIALOG_MAP_MAIN_ROWS+1 &&
    TP_BAR_LEFT%8==3 && TP_SCROLL_WIDTH==5 &&
    (TP_DIALOG_TOP+2)%8==0 && TP_PITCH==12?1:-1];
static u16 tp_cache_dialog_text(const char *text,volatile u16 *mask,u16 cols){
    u16 x=0,end=0;
    for(;*text;text++){
        u8 code=*text;
        const u8 *glyph=editor_glyph(0,code);
        u16 col=x/8,shift=x&7;
        if(col>=cols)break;
        end=(x+15)/8;
        volatile u16 *dest=mask+col*8;
        for(u16 n=0;n<8;n++){
            u16 bits=((u16)glyph[n]<<8)>>shift;
            dest[n]|=bits>>8;
            if(shift&&col+1<cols)dest[n+8]|=bits&255;
        }
        x+=editor_advances[0][code];
    }
    return end>cols?cols:end;
}
static volatile u16 *tp_dialog_tile(u16 col,u16 y){
    u16 tile=tp_baked_names[(y/8)*TP_DLG_COLS+col];
    return D+TP_DIALOG_UPLOAD+tile*16;
}
/* Expand one 8-bit line mask into eight 4-bit pixels with one ROM read. */
extern const u32 editor_decoded_mask_words[256];
static void tp_paint_dialog_text(const volatile u16 *mask,u16 col,u16 y,u16 cols,u16 paper){
    u32 fill=(u32)paper*0x11111111UL,delta=(u32)(paper^(paper+1))*0x11111111UL;
    u16 split=y&4;
    const u16 *names=tp_baked_names+(y/8)*TP_DLG_COLS+col;
    for(u16 x=0;x<cols;x++){
        volatile u32 *out=(volatile u32 *)(D+TP_DIALOG_UPLOAD+names[x]*16)+split;
#define TP_PAINT_LINE() (*out++=fill^(editor_decoded_mask_words[*mask++]&delta))
        TP_PAINT_LINE();TP_PAINT_LINE();TP_PAINT_LINE();TP_PAINT_LINE();
        if(split)out=(volatile u32 *)(D+TP_DIALOG_UPLOAD+names[x+TP_DLG_COLS]*16);
        TP_PAINT_LINE();TP_PAINT_LINE();TP_PAINT_LINE();TP_PAINT_LINE();
#undef TP_PAINT_LINE
    }
}
static void tp_update_dialog(u16 first){
    for(u16 row=0;row<TP_ROWS;row++){
        u16 index=first+row,y=TP_DIALOG_TOP+row*TP_PITCH+2;
        u16 previous=U.tp.painted_first==TP_NO_FOCUS?PREVIEW_TRACK_COUNT:U.tp.painted_first+row;
        u16 paper=(row&1)?TP_LIST_ODD_PAPER:TP_LIST_EVEN_PAPER;
        volatile u16 *mask=D+TP_DIALOG_INK+index*TP_NAME_COLS*8;
        if(!(U.tp.ink_ready&(1<<index))){
            for(u16 n=0;n<TP_NAME_COLS*8;n++)mask[n]=0;
            if(index<U.tp.total){
                const PreviewTrackEntry *entry=U.tp.entries+index;
                U.tp.name_cols[index]=tp_cache_dialog_text(entry->name,mask,TP_NAME_COLS);
            }
            U.tp.ink_ready|=1<<index;
        }
        u16 cols=U.tp.name_cols[index];
        if(previous<U.tp.total&&U.tp.name_cols[previous]>cols)cols=U.tp.name_cols[previous];
        tp_paint_dialog_text(mask,TP_NAME_LEFT/8,y,cols,paper);
        if(row&1)service();
    }
    U.tp.painted_first=first;
    if(U.tp.total>TP_ROWS){
        u16 length=TP_ROWS*TP_PITCH;
        u16 start=length*first/U.tp.total,end=length*(first+TP_ROWS)/U.tp.total;
        /* The bar uses the last five pixels of a tile. Preserve the first three. */
        for(u16 y=TP_DIALOG_TOP;y<TP_DIALOG_TOP+length;){
            u16 end_y=(y|7)+1;
            if(end_y>TP_DIALOG_TOP+length)end_y=TP_DIALOG_TOP+length;
            volatile u16 *bar=tp_dialog_tile(TP_BAR_LEFT/8,y)+(y&7)*2;
            for(;y<end_y;y++,bar+=2){
                u16 row=y-TP_DIALOG_TOP,color=row>=start&&row<end?TP_WHITE:TP_BLACK;
                bar[0]=(bar[0]&0xfff0)|color;
                bar[1]=color*0x1111;
            }
        }
    }
}
static void tp_prepare_dialog(void){
    decode(track_preview_dialog,D+TP_DIALOG_UPLOAD,(TP_BAKED_MUTABLE_TILES+TP_BAKED_STATIC_TILES)*16);
    U.tp.ink_ready=0;
    U.tp.painted_first=TP_NO_FOCUS;
    U.tp.list_bank=0;
    U.tp.slot_tiles=TP_BAKED_SLOT_TILE;
}
/* Each group is one even label tile followed by the two odd label tiles. */
static u16 tp_slot_row(u16 y,u16 first){
    if(y<TP_LABEL_FIRST||y>=TP_LABEL_END)return TP_NO_FOCUS;
    u16 band=y-TP_LABEL_FIRST,phase=band%3,index=first+2*(band/3)+(phase!=0);
    if(index>=U.tp.total||U.tp.entries[index].id<MENU_TRACK_COUNT)return TP_NO_FOCUS;
    return (U.tp.entries[index].id-MENU_TRACK_COUNT)*3+phase;
}
static __inline__ __attribute__((always_inline)) u16 tp_list_tile(u16 tile,u16 bank,u16 x,u16 slot_row){
    u16 slot_col=x-TP_SLOT_LEFT/8;
    if(slot_row!=TP_NO_FOCUS&&slot_col<TP_SLOT_COLS){
        u16 phase=slot_row%3;
        if(slot_col<TP_SLOT_PREFIX_COLS)return U.tp.slot_tiles+slot_col*3+phase;
        return U.tp.slot_tiles+slot_row/3*(3*TP_SLOT_VARIANT_COLS)+slot_col*3+phase;
    }
    return tile<TP_DIALOG_MUTABLE_TILES?tile+bank*TP_DIALOG_MUTABLE_TILES:tile;
}
static void tp_build_popup_map(u16 show,u16 first,u16 focus){
    u16 base=tp_vram(1-U.tp.bank)/32;
    u16 top=TP_LIST_TOP+(focus-first)*TP_PITCH;
    volatile u16 *out=D+TP_DIALOG_FULL_MAP;
    for(u16 row=0;row<TP_DLG_H/8;row++){
        u16 y=TP_DLG_Y/8+row,at=y*64;
        const u16 *names=tp_baked_names+row*TP_DLG_COLS;
        u16 slot_row=show?tp_slot_row(row,first):TP_NO_FOCUS;
        u16 highlight=y>=top/8&&y<(top+TP_PITCH+7)/8;
        for(u16 x=0;x<64;x++){
            u16 col=x-TP_DLG_X/8;
            u16 palette=highlight&&x>=TP_LIST_LEFT/8&&x<(TP_LIST_RIGHT+7)/8?0x4000:0x6000;
            *out++=show&&col<TP_DLG_COLS?palette|(base+tp_list_tile(names[col],0,col,slot_row)):
                                       MUSIC_SHADOW[at+x];
        }
        service();
    }
}
static void tp_close_popup(void){
    tp_build_popup_map(0,0,0);
    while(!U.quit){
        u16 line=blank_line();
        if((CTRL&8)&&line>=224&&line<=238){
            transfer(D+TP_DIALOG_FULL_MAP,0xe000+TP_DLG_Y*16,TP_DLG_H*16);
            return;
        }
        service();
    }
}
/* Like Track Management, alternate the row inks where 12px rows share an
   8px cell. Focus changes only the name attributes and the private CRAM bank. */
static void tp_focus_names(u16 row,u16 palette) {
    u16 top=TP_LIST_TOP+row*TP_PITCH;
    u16 tile=tp_vram(1-U.tp.bank)/32;
    for(u16 y=top/8;y<(top+TP_PITCH+7)/8;y++){
        u16 x=TP_LIST_LEFT/8;
        u16 local_y=y-TP_DLG_Y/8,slot_row=tp_slot_row(local_y,U.tp.drawn_first);
        const u16 *names=tp_baked_names+local_y*TP_DLG_COLS+x-TP_DLG_X/8;
        address(0xe000+y*128+x*2);
        for(;x<(TP_LIST_RIGHT+7)/8;x++)DATA=(palette<<13)|(tile+tp_list_tile(*names++,U.tp.list_bank,x-TP_DLG_X/8,slot_row));
    }
}
static void tp_focus_palette(u16 row){
    u16 odd=row&1;
    L(0xc00004)=0xc04c0000UL;DATA=odd?0:0x0eee;DATA=odd?0x0eee:0;
    L(0xc00004)=0xc0520000UL;DATA=odd?0x0eee:0;DATA=odd?0:0x0eee;
}
static void tp_publish_focus(u16 first){
    u16 focus=U.tp.focus,row=focus-first;
    u16 old_row=U.tp.drawn_focus==TP_NO_FOCUS?TP_NO_FOCUS:U.tp.drawn_focus-U.tp.drawn_first;
    if(old_row!=row){
        if(old_row!=TP_NO_FOCUS)tp_focus_names(old_row,3);
        /* The other row's inks retain ordinary black paper and white text. */
        tp_focus_palette(row);
        tp_focus_names(row,2);
    }
    U.tp.drawn_first=first;U.tp.drawn_focus=focus;
}
static void tp_footer_names(u16 inverted){
    u16 base=0x6000|tp_vram(1-U.tp.bank)/32;
    address(0xe000+(TP_FOOTER_Y/8)*128+TP_CANCEL_COL*2);
    for(u16 i=0;i<sizeof(tp_cancel_names)/sizeof(*tp_cancel_names);i++)
        DATA=base+tp_cancel_names[i][inverted];
}
static void tp_list_focus_vblank(void) {
    if(!U.tp.popup||!U.tp.shown||U.tp.list_drawing||U.tp.first!=U.tp.drawn_first||blank_line()>244)return;
    if(U.tp.focus!=U.tp.drawn_focus){tp_publish_focus(U.tp.first);T[52]=U.tp.drawn_focus;}
    if(U.tp.footer_focus!=U.tp.footer_drawn){
        tp_footer_names(U.tp.footer_focus);
        U.tp.footer_drawn=U.tp.footer_focus;
    }
}
static void tp_prepare_list_map(u16 bank,u16 first,u16 row){
    const u16 *source=tp_baked_list_maps[(1-U.tp.bank)*2+bank];
    volatile u16 *dest=U.ui_names;
    for(u16 n=0;n<TP_DIALOG_MAP_MAIN_ROWS*4;n++){
        __asm__ volatile(".rept 8\n move.l (%0)+,(%1)+\n .endr"
                         : "+a"(source),"+a"(dest)::"memory","cc");
    }
    /* The final tile row fits in the idle full-popup staging area. */
    volatile u16 *tail=D+TP_DIALOG_FULL_MAP;
    for(u16 x=0;x<64;x++)tail[x]=source[x];
    u16 base=tp_vram(1-U.tp.bank)/32,top=TP_LIST_TOP+row*TP_PITCH;
    for(u16 y=TP_DIALOG_MAP_ROW;y<TP_DIALOG_MAP_ROW+TP_DIALOG_MAP_ROWS;y++){
        u16 slot_row=tp_slot_row(y-TP_DLG_Y/8,first);
        u16 map_row=y-TP_DIALOG_MAP_ROW;
        dest=map_row<TP_DIALOG_MAP_MAIN_ROWS?U.ui_names+map_row*64:tail;
        if(slot_row!=TP_NO_FOCUS)for(u16 x=0;x<TP_SLOT_COLS;x++)
            dest[(TP_DLG_X+TP_SLOT_LEFT)/8+x]=0x6000|
                (base+tp_list_tile(0,bank,TP_SLOT_LEFT/8+x,slot_row));
        if(y>=top/8&&y<(top+TP_PITCH+7)/8)
            for(u16 x=TP_LIST_LEFT/8;x<(TP_LIST_RIGHT+7)/8;x++)dest[x]^=0x2000;
    }
}
enum { TP_OPEN_MUTABLE=3,TP_OPEN_STATIC,TP_OPEN_STATIC_TAIL,TP_OPEN_SLOTS,TP_OPEN_MAP };
static void tp_open_vblank(u16 state,u16 first,u16 focus){
    u16 base=tp_vram(1-U.tp.bank),line=blank_line();
    if(line<224||line>228)return;
    if(state==TP_OPEN_MUTABLE){
        transfer(D+TP_DIALOG_UPLOAD,base,TP_DIALOG_MUTABLE_BYTES);
        U.tp.list_upload=TP_OPEN_STATIC;
    }else if(state==TP_OPEN_STATIC){
        transfer(D+TP_DIALOG_UPLOAD+TP_DIALOG_MUTABLE_BYTES/2,
                 base+2*TP_DIALOG_MUTABLE_BYTES,TP_DIALOG_MUTABLE_BYTES);
        U.tp.list_upload=TP_OPEN_STATIC_TAIL;
    }else if(state==TP_OPEN_STATIC_TAIL){
        transfer(D+TP_DIALOG_UPLOAD+TP_DIALOG_MUTABLE_BYTES,
                 base+3*TP_DIALOG_MUTABLE_BYTES,TP_BAKED_STATIC_TILES*32-TP_DIALOG_MUTABLE_BYTES);
        U.tp.list_upload=U.tp.total>MENU_TRACK_COUNT?TP_OPEN_SLOTS:TP_OPEN_MAP;
    }else if(state==TP_OPEN_SLOTS){
        transfer(TP_SLOT_ART,base+TP_BAKED_SLOT_TILE*32,TP_SLOT_TILES*32);
        U.tp.list_upload=TP_OPEN_MAP;
    }
    if(U.tp.list_upload!=TP_OPEN_MAP||!(CTRL&8)||blank_line()>239)return;
    transfer(D+TP_DIALOG_FULL_MAP,0xe000+TP_DLG_Y*16,TP_DLG_H*16);
    tp_focus_palette(focus-first);
    while(!(CTRL&0x200)){}
    U.tp.shown=1;U.tp.drawn_first=first;U.tp.drawn_focus=focus;
    T[52]=focus;U.tp.list_upload=U.tp.list_drawing=0;
}
static void tp_scroll_vblank(void){
    u16 state=U.tp.list_upload;
    if(!state)return;
    u16 first=U.tp.list_upload_first,focus=U.tp.list_upload_focus;
    if(first!=U.tp.first||!U.tp.popup||U.quit){
        U.tp.list_upload=U.tp.list_drawing=0;
        return;
    }
    if(state>=TP_OPEN_MUTABLE){tp_open_vblank(state,first,focus);return;}
    u16 bank=1-U.tp.list_bank,base=tp_vram(1-U.tp.bank)+bank*TP_DIALOG_MUTABLE_BYTES;
    u16 line=blank_line();
    if(state==1){
        if(line<224||line>228)return;
        transfer(D+TP_DIALOG_UPLOAD,base,TP_DIALOG_MUTABLE_BYTES);
        T[57]=blank_line();T[56]=(CTRL&8)?2:0;
        U.tp.list_upload=2;
        line=blank_line();
    }
    /* Only the final map makes the new tiles visible. Starting on line 247
       still leaves both map uploads and the focus palette inside NTSC blank. */
    if(!(CTRL&8)||line<224||line>247)return;
    transfer(U.ui_names,0xe000+TP_DIALOG_MAP_ROW*128,TP_DIALOG_MAP_MAIN_ROWS*128);
    transfer(D+TP_DIALOG_FULL_MAP,0xe000+(TP_DIALOG_MAP_ROW+TP_DIALOG_MAP_MAIN_ROWS)*128,128);
    tp_focus_palette(focus-first);
    while(!(CTRL&0x200)){}
    U.tp.list_bank=bank;U.tp.drawn_first=first;U.tp.drawn_focus=focus;
    T[55]=blank_line();if(CTRL&8)T[56]|=1;
    T[52]=focus;
    U.tp.list_upload=U.tp.list_drawing=0;
}
static void tp_draw_popup(void){
    u16 first=U.tp.first;
    if(U.tp.list_upload){
        if(first==U.tp.list_upload_first)return;
        U.tp.list_upload=0;
    }
    if(U.tp.shown&&first==U.tp.drawn_first){U.tp.list_drawing=0;return;}
    U.tp.list_drawing=1;
    if(!U.tp.shown)tp_prepare_dialog();
    tp_update_dialog(first);
    if(U.tp.shown){
        if(first!=U.tp.first||!U.tp.popup||U.quit){U.tp.list_drawing=0;return;}
        u16 focus=U.tp.focus;
        tp_prepare_list_map(1-U.tp.list_bank,first,focus-first);
        U.tp.list_upload_first=first;U.tp.list_upload_focus=focus;
        __asm__ volatile("":::"memory");
        U.tp.list_upload=1;
        return;
    }
    if(first!=U.tp.first||!U.tp.popup||U.quit){U.tp.list_drawing=0;return;}
    u16 focus=U.tp.focus;
    tp_build_popup_map(1,first,focus);
    U.tp.list_upload_first=first;U.tp.list_upload_focus=focus;
    __asm__ volatile("":::"memory");
    U.tp.list_upload=TP_OPEN_MUTABLE;
}
static void tp_scroll(u16 first){
    u16 limit=U.tp.total>TP_ROWS?U.tp.total-TP_ROWS:0;
    U.tp.first=first>limit?limit:first;
    if(U.tp.focus<U.tp.first)U.tp.focus=U.tp.first;
    if(U.tp.focus>=U.tp.first+TP_ROWS)U.tp.focus=U.tp.first+TP_ROWS-1;
}
static void tp_open_popup(void){
    U.tp.focus=0;
    for(u16 i=0;i<U.tp.total;i++)if(U.tp.entries[i].id==U.tp.current)U.tp.focus=i;
    U.tp.first=0;tp_scroll(U.tp.focus>=TP_ROWS?U.tp.focus-TP_ROWS+1:0);
    U.tp.popup=1;U.tp.dragging=U.tp.footer_focus=U.tp.footer_drawn=0;T[16]=65535;
}
static void tp_input(const MouseSample *mouse,u16 pad_activated){
    if(U.quit)return;
    u16 pressed=U.input.pressed,click=U.input.clicked;
    u16 move=U.input.connected&&(mouse->dx||mouse->dy||(click&MOUSE_LEFT));
    if(U.tp.popup){
        UiPrompt cancel=ui_prompt(TP_DLG_X+12+UI_OPTIONS_FOOTER_SECOND_X,TP_FOOTER_Y,UI_PROMPT_CANCEL,1);
        u16 footer=U.input.connected?ui_prompt_at(&cancel,1,U.input.x,U.input.y):0;
        U.tp.footer_focus=footer;
        u16 activate=pressed&(PAD_A|PAD_START);
        if((pressed&PAD_B)||(click&(MOUSE_RIGHT|MOUSE_START))||
           ((click&MOUSE_LEFT)&&footer)){
            U.tp.popup=0;U.tp.dragging=0;return;
        }
        if(pressed&(PAD_UP|PAD_DOWN)){
            U.tp.focus=(U.tp.focus+U.tp.total+((pressed&PAD_UP)?-1:1))%U.tp.total;
            if(U.tp.focus<U.tp.first)tp_scroll(U.tp.focus);
            else if(U.tp.focus>=U.tp.first+TP_ROWS)tp_scroll(U.tp.focus-TP_ROWS+1);
        }
        s16 p=U.input.y-TP_LIST_TOP,x=U.input.x;
        u16 length=TP_ROWS*TP_PITCH,hit=0;
        if(!(U.input.buttons&MOUSE_LEFT))U.tp.dragging=0;
        if((click&MOUSE_LEFT)&&U.tp.total>TP_ROWS&&p>=0&&p<length&&
           x>=TP_SCROLL_X-1&&x<TP_SCROLL_X+TP_SCROLL_WIDTH+2){
            U.tp.dragging=1;U.tp.grab=ui_scrollbar_grab(p,length,U.tp.total,TP_ROWS,U.tp.first);
        }
        if(U.tp.dragging){
            U.tp.footer_focus=0;
            tp_scroll(ui_scrollbar_scroll(p,U.tp.grab,length,U.tp.total,U.tp.total-TP_ROWS));
            return;
        }
        if(move&&p>=0&&p<length&&x>=TP_LIST_LEFT&&x<TP_LIST_RIGHT){
            u16 i=U.tp.first+p/TP_PITCH;
            if(i<U.tp.total){U.tp.focus=i;hit=1;}
        }
        if(activate||(hit&&(click&MOUSE_LEFT)&&!pad_activated)){
            U.tp.next=U.tp.entries[U.tp.focus].id;U.tp.popup=0;
        }
        return;
    }
    if((pressed&PAD_B)||(click&(MOUSE_RIGHT|MOUSE_START))){U.target=MENU_MAIN;U.quit=1;return;}
    u16 hit=0;
    if(move)for(u16 i=0;i<3;i++){
        const u16 *b=track_preview_bounds+i*4;
        if(U.input.x>=b[0]&&U.input.x<b[1]&&U.input.y>=b[2]&&U.input.y<b[3]){focus(i);hit=1;}
    }
    if(pressed&PAD_LEFT)focus((U.focus+2)%3);
    if(pressed&PAD_RIGHT)focus((U.focus+1)%3);
    if((pressed&(PAD_A|PAD_START))||(hit&&(click&MOUSE_LEFT)&&!pad_activated)){
        if(!U.focus)tp_open_popup();
        else{U.target=U.focus==1?MENU_EDITOR:MENU_MAIN;U.quit=1;}
    }
}
static const char *tp_label(u16 id){
    for(u16 i=0;i<U.tp.total;i++)if(U.tp.entries[i].id==id)return U.tp.entries[i].name;
    return "UNSAVED";
}
static u16 tp_update_header(void){
    u16 ticks;
    u16 count=tp_prepare_header(U.tp.current,tp_label(U.tp.current),&ticks);
    if(!U.loading){
        do {blank();} while(!tp_preview_interrupted()&&blank_line()>238);
        if(tp_preview_interrupted())return 0;
    }
    tp_upload_header(count);
    tp_remember_header();
    T[54]=ticks;
    return 1;
}
static void track_preview_page(void){
    U.tp=(TrackPreview){0};U.tp.next=TP_NO_FOCUS;U.focus=0;
    tp_directory();
    video_setup(0,0);
    CTRL=0x8238;CTRL=0x8d3d;address(0xf400);DATA=0;DATA=0;
    decode(track_preview_chrome,D,TP_CHROME_TILES*16+160+64);
    black_dma(D,0x9600,TP_CHROME_TILES*32);
    for(u16 i=0;i<40;i++)U.sat[i]=0;
    for(u16 x=0;x<2048;x++)MUSIC_SHADOW[x]=TP_EMPTY;
    for(u16 y=0;y<4;y++)for(u16 x=0;x<40;x++)
        MUSIC_SHADOW[(23+y)*64+x]=D[TP_CHROME_TILES*16+y*40+x];
    /* Loading can cross VBlank. Keep the CRAM address owned for all four
       banks so the cursor service cannot redirect the remaining writes. */
    u16 mask;
    __asm__ volatile("move.w %%sr,%0\n move.w #0x2700,%%sr":"=d"(mask)::"memory","cc");
    L(0xc00004)=0xc0000000UL;
    for(u16 i=0;i<64;i++)DATA=D[TP_CHROME_TILES*16+160+i];
    __asm__ volatile("move.w %0,%%sr"::"d"(mask):"memory","cc");
    black_dma(MUSIC_SHADOW,0xe000,4096);
    black_dma(TP_WAIT_ART,0xbc00,TP_WAIT_TILES*32);
    black_dma(ui_cursor,TP_CURSOR_TILE*32,128);black_dma(ui_corner,TP_CORNER_TILE*32,32);
    const u8 *raw=editor_preview_track(U.tp.current,service);
    if(!raw)raw=editor_preview_track(menu_track_index,service);
    /* Reveal the static page while the first course is drawing, so the
       controls can cancel it or open the list even for a dense SRAM map. */
    tp_initial_sky(raw[900]);
    black_dma(D+TP_SKY_WORD,tp_sky_vram(0),U.tp.sky*32);
    black_dma(D+TP_BACK_WORD,tp_names_vram(0),4096);
    tp_update_header();
    T[44]=U.tp.current;T[45]=U.tp.total;
    CTRL=0x8405;
    reveal(0);
    u16 displayed=TP_NO_FOCUS,header_dirty=0;
    while(!U.quit||U.tp.next!=TP_NO_FOCUS){
        /* Drain an accepted list choice even if Back arrived before the
           foreground could process it. Saved tracks must be read before
           editor_preview_select copies them out of the cartridge buffer. */
        if(U.tp.next!=TP_NO_FOCUS){
            u16 id=U.tp.next;U.tp.next=TP_NO_FOCUS;
            if(id!=U.tp.current){
                const u8 *selected=editor_preview_track(id,service);
                if(selected&&editor_preview_select(id)){
                    U.tp.current=id;raw=selected;header_dirty=1;
                    T[44]=id;
                }
            }
        }
        if(U.quit)continue;
        if(U.tp.popup){
            if(!U.tp.shown||U.tp.drawn_first!=U.tp.first)
                tp_draw_popup();
        }else{
            if(U.tp.shown){
                U.tp.list_upload=U.tp.list_drawing=0;
                tp_close_popup();U.tp.shown=0;T[16]=65535;
            }
            if(header_dirty&&!tp_preview_interrupted())header_dirty=!tp_update_header();
            if(displayed!=U.tp.current&&!tp_preview_interrupted()){
                U.tp.busy=1;
                if(tp_present(raw))displayed=U.tp.current;
                U.tp.busy=0;
            }
        }
        service();
        T[48]=U.tp.focus;T[49]=U.tp.first;T[50]=U.tp.shown;
    }
}
