#ifndef BOARD_H
#define BOARD_H
#include <stdint.h>
/* Reset clock HSI 8 MHz. TIM3 increments at nominal 1 MHz. */
#define R32(x) (*(volatile uint32_t *)(x))
#define RCC2 R32(0x40021018u)
#define RCC1 R32(0x4002101cu)
#define ACL R32(0x40010800u)
#define ACH R32(0x40010804u)
#define AI  R32(0x40010808u)
#define AS  R32(0x40010810u)
#define AR  R32(0x40010814u)
#define BCL R32(0x40010c00u)
#define BCH R32(0x40010c04u)
#define BI  R32(0x40010c08u)
#define BS  R32(0x40010c10u)
#define BR  R32(0x40010c14u)
#define TIM3(x) R32(0x40000400u+(x))
#define USART1(x) R32(0x40013800u+(x))
#define SCL (1u<<10)
#define SDA (1u<<11)
static void board_init(void) {
    RCC2 |= (1u<<2)|(1u<<3)|(1u<<14);
    RCC1 |= (1u<<1);
    (void)RCC1;
    BS=SCL|SDA|3;
    BCL=(BCL&~0xffu)|0x88;               /* PB0/PB1, pull up */
    BCH=(BCH&~0xff00u)|0x6600;           /* PB10/PB11 open drain */
    AS=1u<<4;
    AR=(1u<<5)|(1u<<6)|(1u<<7);
    ACL=(ACL&0xffffu)|0x28220000u;       /* CS, CLK, DO pulled down, DI */
    ACH=(ACH&~0xf0u)|0xa0;               /* PA9 TX only */
    USART1(8)=833;
    USART1(12)=0x2008;
    TIM3(0x28)=7; TIM3(0x2c)=65535; TIM3(0x14)=1; TIM3(0)=1;
}
static uint32_t usec(void) {
    static uint16_t last;
    static uint32_t elapsed;
    uint16_t now=(uint16_t)TIM3(0x24);
    elapsed+=(uint16_t)(now-last);
    last=now;
    return elapsed;
}
static void wait_us(uint32_t n) {
    uint32_t t=usec();
    while(usec()-t<n) { }
}
static int put_if_ready(char ch) {
    if(!(USART1(0)&128)) return 0;
    USART1(4)=(uint32_t)ch;
    return 1;
}
static unsigned buttons(void) { return ~BI&3; }

static void select_flash(int selected) { if(selected) AR=16; else AS=16; }
static uint8_t spi(uint8_t data) {
    /* Software SPI mode 0. No busy waits on unconnected peripherals. */
    unsigned value=0;
    for(unsigned mask=128;mask;mask>>=1) {
        if(data&mask) AS=128; else AR=128;
        AS=32;
        value=(value<<1)|((AI>>6)&1);
        AR=32;
    }
    return (uint8_t)value;
}
static int clock_up(void) {
    BS=SCL;
    uint32_t t=usec();
    while(!(BI&SCL)) if(usec()-t>250) return 0;
    wait_us(4);
    return 1;
}
static int start_i2c(void) {
    BS=SDA; wait_us(5);
    if(!clock_up() || !(BI&SDA)) return 0;
    BR=SDA; wait_us(5); BR=SCL;
    return 1;
}
static void stop_i2c(void) {
    BR=SCL|SDA; wait_us(5);
    (void)clock_up(); BS=SDA; wait_us(5);
}
static int bit_i2c(int high) {
    if(high) BS=SDA; else BR=SDA;
    wait_us(5);
    if(!clock_up()) return -1;
    int data=(BI&SDA)!=0;
    BR=SCL;
    return data;
}
static int send_i2c(uint8_t value) {
    for(int mask=128;mask;mask>>=1) if(bit_i2c(value&mask)<0) return 0;
    return bit_i2c(1)==0;
}
static int write_i2c(uint8_t addr,uint8_t reg,uint8_t value) {
    int ok=start_i2c() && send_i2c(addr<<1) && send_i2c(reg) && send_i2c(value);
    stop_i2c();
    return ok;
}
static int read_i2c(uint8_t addr,uint8_t reg,uint8_t *p,unsigned n) {
    int ok=start_i2c() && send_i2c(addr<<1) && send_i2c(reg) &&
           start_i2c() && send_i2c((addr<<1)|1);
    for(unsigned k=0;ok && k<n;k++) {
        unsigned v=0;
        for(int i=0;i<8;i++) {
            int b=bit_i2c(1);
            if(b<0) { ok=0; break; }
            v=(v<<1)|(unsigned)b;
        }
        if(ok && bit_i2c(k+1==n)<0) ok=0;
        p[k]=(uint8_t)v;
    }
    stop_i2c();
    return ok;
}
#endif
