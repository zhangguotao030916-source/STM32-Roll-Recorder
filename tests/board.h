#include <stdint.h>
#include <stdbool.h>
/* Test-only SRAM is deliberately mapped outside the MCU memory. */
#define CFG ((volatile uint32_t*)0x30000000u)
#define UART ((volatile uint8_t*)0x30010000u)
#define FLASH8 ((volatile uint8_t*)0x30020000u)
#define FINISH (*(volatile uint32_t*)0x30030000u)
enum { UNTIL, KEY1, KEY0, MPU, JEDEC, CLOCK, BYTES, NSAMPLE, FIRST_BUTTON_SAMPLE, ERROR_CODE, WRITES, MIN_WRITE, MAX_WRITE, KEY1WIDTH, TX_US, SKIP_SAMPLE, PARTIAL,
       WHO, ARM_AT, ARM_WIDTH, MOTION, BAD_CFG, CFG_WRITES, FIRST_WRITE, TILT_START };
static uint8_t imu_reg[256];
static void advance(uint32_t dt) {
    CFG[CLOCK]+=dt;
    if(CFG[CLOCK]>=CFG[UNTIL]) FINISH=1;
}
static void fail_harness(unsigned val) { CFG[ERROR_CODE]=val; FINISH=val; }
static void board_init(void) { CFG[MIN_WRITE]=~0u; }
static uint32_t usec(void) { advance(11); return CFG[CLOCK]; }
static void wait_us(uint32_t n) { advance(n); }
static uint32_t next_tx;
static int put_if_ready(char c) {
    if(CFG[CLOCK]<next_tx) { advance(21); return 0; }
    if(CFG[BYTES]>=65530) fail_harness(10);
    UART[CFG[BYTES]++]=(uint8_t)c;
    next_tx=CFG[CLOCK]+CFG[TX_US];
    return 1;
}
static unsigned buttons(void) {
    uint32_t now=CFG[CLOCK], mask=0;
    if(CFG[KEY1] && now>=CFG[KEY1] && now<CFG[KEY1]+CFG[KEY1WIDTH]) {
       if(!CFG[FIRST_BUTTON_SAMPLE]) CFG[FIRST_BUTTON_SAMPLE]=CFG[NSAMPLE];
       mask|=2;
    }
    if(CFG[KEY0] && now>=CFG[KEY0] && now<CFG[KEY0]+110000) mask|=1;
    if(CFG[ARM_AT] && now>=CFG[ARM_AT] && now<CFG[ARM_AT]+CFG[ARM_WIDTH]) mask|=1;
    return mask;
}
static int read_i2c(uint8_t addr,uint8_t reg,uint8_t *p,unsigned n) {
    advance(180);
    if(!CFG[MPU] || addr!=CFG[MPU])return 0;
    if(reg==0x75 && n==1) { p[0]=CFG[WHO]; return 1; }
    if(n==1) { p[0]=imu_reg[reg] ^ (reg==CFG[BAD_CFG] ? 1 : 0); return 1; }
    if(reg==0x3B && n==14) {
       unsigned sample=++CFG[NSAMPLE];
       if(CFG[SKIP_SAMPLE] && sample==CFG[SKIP_SAMPLE]%10000) {
           if(CFG[SKIP_SAMPLE]<10000) return 0;
           for(unsigned k=0;k<n;k++) p[k]=0;
           p[9]=1; return 1;
       }
       for(unsigned k=0;k<n;k++) p[k]=0;
       int ay=0,az=16384;
       unsigned t=CFG[CLOCK]/1000;
       if(!CFG[MOTION]) ay=sample;
       else if(t>=CFG[TILT_START] && (CFG[MOTION]!=4 || t<11000 || t>=14500)) {
           ay=CFG[MOTION]==2 ? 750 : (CFG[MOTION]==3 ? -12000 : 12000);
           az=CFG[MOTION]==2 ? 16360 : 11000;
       }
       p[2]=(uint16_t)ay>>8; p[3]=(uint8_t)ay;
       p[4]=(uint16_t)az>>8; p[5]=(uint8_t)az;
       p[9]=1;
       return 1;
    }
    fail_harness(20+reg);
    return 0;
}
static int write_i2c(uint8_t addr,uint8_t reg,uint8_t value) {
    advance(120);
    if(!CFG[MPU] || addr!=CFG[MPU])return 0;
    imu_reg[reg]=value; CFG[CFG_WRITES]++;
    return 1;
}
static uint8_t op,cs,wel;
static uint32_t idx,addr0,busy_until;
static void select_flash(int selected) {
    if(selected) { idx=0; addr0=0; op=0; cs=1; }
    else {
       if(cs && op==2 && idx>4) { wel=0; busy_until=CFG[CLOCK]+890; }
       cs=0;
    }
}
static uint8_t spi(uint8_t data) {
    if(!cs)fail_harness(300);
    advance(3);
    uint32_t k=idx++;
    if(!k) {
       op=data;
       if(op==6)wel=1;
       else if(op==4)wel=0;
       else if(op!=2 && op!=3 && op!=5 && op!=0x9F)fail_harness(400+op);
       return 0xFF;
    }
    if(op==0x9F) return k<=3 ? (uint8_t)(CFG[JEDEC]>>(8*(3-k))) : 0xFF;
    if(op==5) return (wel?2:0) | (CFG[CLOCK]<busy_until?1:0);
    if(op!=2 && op!=3)fail_harness(710);
    if(k<=3) { addr0=(addr0<<8)|data; return 0xFF; }
    uint32_t address=addr0+k-4;
    if(address<0x7F0000u || address>=0x800000u)fail_harness(711);
    uint32_t index=address&65535u;
    if(op==3)return FLASH8[index];
    if(!wel || CFG[CLOCK]<busy_until || address/256!=addr0/256)fail_harness(712);
    if(!CFG[FIRST_BUTTON_SAMPLE] && (!CFG[ARM_AT] || CFG[CLOCK]/1000<CFG[TILT_START]+1000))fail_harness(713);
    if(!CFG[WRITES]) CFG[FIRST_WRITE]=CFG[CLOCK];
    if(FLASH8[index]!=255)fail_harness(714);
    CFG[WRITES]++;
    if(index<CFG[MIN_WRITE])CFG[MIN_WRITE]=index;
    if(index>CFG[MAX_WRITE])CFG[MAX_WRITE]=index;
    FLASH8[index]&=data;
    if(CFG[PARTIAL] && CFG[WRITES]>=CFG[PARTIAL]) FINISH=2;
    return 0xFF;
}
