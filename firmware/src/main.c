#include <stdint.h>
#include <math.h>
#include "board.h"
#include "tilt.h"

typedef struct { int16_t ay,az,gx,acc,roll; } Frame;
enum { LENGTH=300, PRE=200, SLOTS=16, START=0x7f0000, MAGIC_V1=0x31425842, MAGIC=0x32425842 };
_Static_assert(sizeof(Frame)==10, "layout");
static Frame ring[LENGTH], saved[LENGTH];
static uint8_t scratch[256];
static uint32_t id;
static int available, latest=-1, ram_only;
static uint8_t imu,imu_who;
static const char *state="NO_IMU";
static int16_t acc_angle,roll_angle;
/* 0 for manual/legacy, otherwise 'T1' and the signed baseline. */
static uint32_t event_kind;

/* Small polled FIFO to avoid 30 ms UART stalls while sampling. */
static char queue[256];
static unsigned head,tail;
static void drain(void) {
    if(head!=tail && put_if_ready(queue[tail])) tail=(tail+1)&255;
}
static void put(char c) {
    while(((head+1)&255)==tail) drain();
    queue[head]=c;
    head=(head+1)&255;
}
static void text(const char *s) { while(*s) put(*s++); }
static void line(const char *s) { text(s); text("\r\n"); }
static void flush(void) { while(head!=tail) drain(); }
static void num(int n) {
    if(n<0) { put('-'); n=-n; }
    if(n>=10) num(n/10);
    put((char)('0'+n%10));
}
static void field(int n) { put(',');num(n); }
static void hex(uint32_t n,unsigned digits) {
    while(digits) put("0123456789ABCDEF"[(n>>(4*--digits))&15]);
}
static void status(void) {
    text("S,"); hex(imu_who,2); put(','); hex(id,6); put(','); text(state);
    field(available); field(acc_angle); field(roll_angle); line("");
}
static uint32_t crc32(const void *src,unsigned n) {
    const uint8_t *p=src;
    uint32_t v=~0u;
    while(n--) {
        v^=*p++;
        for(int i=0;i<8;i++) v=(v>>1)^((v&1)?0xedb88320u:0);
    }
    return ~v;
}
static uint32_t identify(void) {
    select_flash(1);spi(0x9f);
    uint32_t v=0;
    for(int k=0;k<3;k++) v=(v<<8)|spi(0xff);
    select_flash(0);
    return v;
}
static int supported(void) { return id==0xef4017 || id==0xef6017; }
static void command(uint8_t c) { select_flash(1);spi(c);select_flash(0); }
static uint8_t reg1(void) {
    select_flash(1);spi(5);uint8_t v=spi(0xff);select_flash(0);
    return v;
}
static void address(uint8_t c,uint32_t a) {
    select_flash(1);spi(c);spi(a>>16);spi(a>>8);spi(a);
}
static void read_mem(uint32_t a,void *dst,unsigned n) {
    uint8_t *p=dst;
    address(3,a);
    while(n--) *p++=spi(0xff);
    select_flash(0);
}
static unsigned base(int slot) { return START+4096u*(unsigned)slot; }
static int blank(uint32_t a,unsigned len) {
    while(len) {
        unsigned n=len>256?256:len;
        read_mem(a,scratch,n);
        for(unsigned j=0;j<n;j++) if(scratch[j]!=0xff) return 0;
        len-=n;
        a+=n;
    }
    return 1;
}
static int write_blank(uint32_t a,const void *src,unsigned n) {
    const uint8_t *p=src;
    if(!n || n>256 || a<START || a>0x800000u-n || (a&255)+n>256) return 0;
    if(!supported() || identify()!=id || (reg1()&0x7f) || !blank(a,n)) return 0;
    command(6);
    if((reg1()&3)!=2) { command(4);return 0; }
    address(2,a);
    for(unsigned i=0;i<n;i++) spi(p[i]);
    select_flash(0);
    uint32_t t=usec();
    while(reg1()&1) if(usec()-t>25000) { command(4);return 0; }
    command(4);
    read_mem(a,scratch,n);
    for(unsigned i=0;i<n;i++) if(scratch[i]!=p[i]) return 0;
    return 1;
}
static int load(int s,Frame *dest) {
    uint32_t h[6];
    if(s<0 || s>=SLOTS || !supported() || identify()!=id) return 0;
    read_mem(base(s),h,sizeof h);
    if((h[0]!=MAGIC && h[0]!=MAGIC_V1) || h[1]!=sizeof saved || h[3]!=~h[2]) return 0;
    read_mem(base(s)+256,dest,sizeof saved);
    if(crc32(dest,sizeof saved)!=h[2]) return 0;
    /* BXB1: legacy 16-byte and existing extended 24-byte headers.
       BXB2: always 24 bytes. An erased extension cannot be a commit. */
    if(h[0]==MAGIC_V1 && h[4]==0xffffffffu && h[5]==0xffffffffu) event_kind=0;
    else {
        if(h[5]!=crc32(h,20)) return 0;
        const int16_t zero=(int16_t)h[4];
        if(h[4] && ((h[4]>>16)!=0x5431u || zero < -2500 || zero > 2500)) return 0;
        event_kind=h[4];
    }
    return 1;
}
static int store(void) {
    if(!supported() || id!=identify() || (reg1()&0x7f)) return 0;
    for(int s=latest+1;s<SLOTS;s++) {
        unsigned a=base(s);
        if(!blank(a,4096)) continue;
        for(unsigned i=0;i<sizeof saved;i+=256) {
            unsigned n=sizeof saved-i;
            if(!write_blank(a+256+i,(const uint8_t*)saved+i,n>256?256:n)) return 0;
        }
        /* Last page operation commits the header only after payload verification. */
        uint32_t h[6]={MAGIC,sizeof saved,crc32(saved,sizeof saved),0,event_kind,0};
        h[3]=~h[2];
        h[5]=crc32(h,20);
        if(!write_blank(a,h,sizeof h) || !load(s,ring)) return 0;
        available++; latest=s;return 1;
    }
    return 0;
}
static void playback(void) {
    const Frame *p=ram_only?saved:ring;
    if(!ram_only) {
        if(latest<0) { line("ERR,NO_RECORD");return; }
        if(!load(latest,ring)) {line("ERR,FLASH_READ");return;}
    }
    if(event_kind) {text("TILT,");num((int16_t)event_kind);line("");}
    line(ram_only?"BEGIN,RAM,300,200":"BEGIN,FLASH,300,200");
    for(int i=0;i<LENGTH;i++,p++) {
        put('F');field(i);field(p->ay);field(p->az);field(p->gx);
        field(p->acc);field(p->roll);line("");
    }
    line("END,300");flush();
}
static int configure_imu(uint8_t addr,uint8_t who) {
    /* Verify every setting used by the conversion and the sample clock.
       On the 0x70 part the accelerometer has its own low-pass filter. */
    static const uint8_t regs[]={0x6b,0x6c,0x1a,0x19,0x1b,0x1c,0x1d};
    static const uint8_t vals[]={1,0,3,4,0,0,3};
    const unsigned count=who==0x70?7:6;
    for(unsigned j=0;j<count;j++) {
        uint8_t v=0;
        if(!write_i2c(addr,regs[j],vals[j])) return 0;
        if(j==0) wait_us(50000);
        if(!read_i2c(addr,regs[j],&v,1) || v!=vals[j]) return 0;
    }
    return 1;
}
static int setup(void) {
    imu_who=0;
    state="NO_IMU";
    for(int addr=0x68;addr<=0x69;addr++) {
        uint8_t who;
        if(!read_i2c(addr,0x75,&who,1)) continue;
        imu_who=who;
        if(who!=0x68 && who!=0x70) {state="IMU_ID"; continue;}
        if(!configure_imu(addr,who)) {state="IMU_CFG"; continue;}
        state="CAL";
        return addr;
    }
    return 0;
}
static int16_t be(const uint8_t *p) { return (int16_t)((p[0]<<8)|p[1]); }
/* Inserted after the UART helpers. One window spans 500 successful intervals.
   The first read is the starting anchor only. No timing is carried across
   setup(), including after an error, a save or a playback. */
enum { PERF_WINDOW = 500 };
typedef struct {
    uint32_t previous, count, minimum, maximum, sum, late_max, read_max;
    unsigned anchored;
} Timing;

static void timing_add(Timing *t, uint32_t start, uint32_t deadline, uint32_t read_us) {
    if (t->anchored) {
        /* Unsigned subtraction tolerates one 32-bit timestamp wrap. */
        const uint32_t dt = start - t->previous;
        const uint32_t late = start - deadline;
        if (!t->count || dt < t->minimum) t->minimum = dt;
        if (dt > t->maximum) t->maximum = dt;
        if (late > t->late_max) t->late_max = late;
        if (read_us > t->read_max) t->read_max = read_us;
        t->sum += dt;
        if (++t->count == PERF_WINDOW) {
            /* Bounded intervals at 10 ms, one line per nominal 5 s. */
            text("PERF");
            field(t->count); field(t->minimum); field(t->maximum);
            field(t->sum); field(t->late_max); field(t->read_max);
            line("");
            t->count = t->sum = t->maximum = t->late_max = t->read_max = 0;
        }
    }
    t->previous = start;
    t->anchored = 1;
}

static int sample(Frame *v) {
    uint8_t bytes[14];
    if(!read_i2c(imu,0x3b,bytes,14)) return 0;
    v->ay=be(bytes+2); v->az=be(bytes+4); v->gx=be(bytes+8);
    if(v->ay==0 && v->az==0) return -1;
    return 1;
}
static uint8_t hist[2],armed[2];
static int press(int pin) {
    hist[pin]=((hist[pin]<<1)|((buttons()>>pin)&1))&7;
    if(hist[pin]==0) armed[pin]=1;
    if(hist[pin]==7 && armed[pin]) {armed[pin]=0;return 1;}
    return 0;
}
static int16_t cdeg(float a) { return (int16_t)(a*100+(a>=0?0.5f:-0.5f)); }
int main(void) {
    board_init();wait_us(30000);
    id=identify();
    if(supported()) for(int i=0;i<SLOTS;i++) if(load(i,ring)) {latest=i;available++;}
    for(;;) {
        imu=(uint8_t)setup();
        acc_angle=roll_angle=0;
        status();
        int cal=0,index=0,got=0,after=0,attempt=0,held=0;
        Tilt tilt={0};
        uint32_t pending_kind=0;
        int32_t sum=0;
        float bias=0,roll=0;
        Timing timing={0};
        uint32_t next=usec(),last=next;
        hist[0]=hist[1]=7;
        armed[0]=armed[1]=0;
        for(;;) {
            next+=10000;
            while((int32_t)(usec()-next)<0) drain();
            uint32_t now=usec();
            int mark=press(1);
            if(press(0) && !after) held=1;
            int request=0;
            if(held) {
                if(hist[0]==0) {
                    if(held<100) {playback();flush();break;}
                    held=0; request=1;
                } else if(held<100) held++;
            }
            if(!imu) {
                if(++attempt==100) break;
                continue;
            }
            if(now-next>=1000) {line("ERR,TIMING");flush();break;}
            Frame v;
            uint32_t read_start=usec();
            int result_read=sample(&v);
            if(result_read!=1) {
                line(result_read==0?"FAULT,I2C":"FAULT,YZ_ZERO");
                line("ERR,IMU_READ");flush();wait_us(200000);break;
            }
            timing_add(&timing,read_start,next,usec()-read_start);
            if(cal<100) {
                sum+=v.gx;
                if(++cal==100) {
                    bias=sum/100.0f;
                    state="WARMUP";status();
                }
                last=now; continue;
            }
            /* Upright bench orientation, limited to +/- 80 degrees of roll. */
            float a=atan2f((float)v.ay,(float)v.az)*57.2957795f;
            float dt=(now-last)*0.000001f;
            last=now;
            roll=got?0.98f*(roll+(v.gx-bias)*dt/131.0f)+0.02f*a:a;
            v.acc=acc_angle=cdeg(a);v.roll=roll_angle=cdeg(roll);
            if(got>=PRE && !after) {
                if(request) {
                    if(tilt.mode) {tilt.mode=OFF;state="READY";}
                    else {tilt_start(&tilt);state="LEVEL";}
                }
                int result=tilt_step(&tilt,v.roll,v.ay,v.az);
                if(result==WATCH) {
                    if(tilt.left==6000) {text("ARM,");num(tilt.zero);line("");}
                    state="ARMED";
                }
                if(result==TIMED_OUT) state="READY";
                if(mark || result==FIRED) {
                    pending_kind=mark?0:(0x54310000u | (uint16_t)tilt.zero);
                    held=0;after=100;state="CAPTURE";status();
                }
            }
            ring[index]=v;
            index=(index+1)%LENGTH;
            if(got<PRE) {
                got++;
                if(got==PRE) state="READY";
            }
            if(after && --after==0) {
                for(unsigned j=0;j<LENGTH;j++) saved[j]=ring[(index+j)%LENGTH];
                event_kind=pending_kind;flush();
#if defined(RAM_TRIAL)
                ram_only=1;
#else
                ram_only=!store();
#endif
                line(ram_only?"SAVE,RAM_ONLY":"SAVE,OK");
                flush();
                break;
            }
            if(++attempt%50==0) status();
        }
    }
}
