#ifndef TILT_H
#define TILT_H
#include <stdint.h>
/* Angles in hundredths of a degree. Caller supplies one sample per 10 ms tick. */
enum { OFF, LEVEL, WATCH, FIRED, TIMED_OUT };
typedef struct {
    int32_t sum;
    int16_t lo,hi,zero;
    uint16_t left;
    uint8_t mode,n;
    int8_t sign;
} Tilt;
static void tilt_start(Tilt *t) {
    t->mode=LEVEL; t->left=1000; t->n=0;
}
static int tilt_step(Tilt *t,int angle,int16_t ay,int16_t az) {
    if(!t->mode) return OFF;
    /* A small YZ projection makes atan2(ay,az) ill-conditioned. */
    uint32_t yz2=(uint32_t)(ay*ay)+(uint32_t)(az*az);
    int valid=yz2>=8192u*8192u;
    if(t->mode==LEVEL) {
        if(!valid || angle < -2500 || angle > 2500) t->n=0;
        else {
            if(!t->n) { t->sum=0; t->lo=t->hi=angle; }
            if(angle<t->lo) t->lo=angle;
            if(angle>t->hi) t->hi=angle;
            t->sum+=angle;
            if(t->hi-t->lo>500) t->n=0;
            else if(++t->n==100) {
                t->zero=t->sum/100; t->mode=WATCH;
                t->n=0; t->sign=0; t->left=6000; return WATCH;
            }
        }
    } else {
        int delta=angle-t->zero;
        int side=(delta>=3000)-(delta<=-3000);
        if(valid && side) {
            if(side!=t->sign) {t->n=0;t->sign=side;}
            /* 21 qualifying samples span 20 nominal sample intervals. */
            if(++t->n==21) {t->mode=OFF;return FIRED;}
        } else t->n=0;
    }
    if(--t->left==0) {t->mode=OFF;return TIMED_OUT;}
    return t->mode;
}
#endif
