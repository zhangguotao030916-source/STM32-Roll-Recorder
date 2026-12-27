#include <stdint.h>
extern uint32_t _stack, _bss, _bss_end, _initdata, _data, _data_end;
extern int main(void);
static void halt(void) { for(;;) { } }
void reset(void) {
    uint32_t *s=&_initdata;
    for(uint32_t *p=&_data;p<&_data_end;) *p++=*s++;
    for(uint32_t *p=&_bss;p<&_bss_end;) *p++=0;
    (void)main();
    halt();
}
/* Polling build: interrupts never enabled. Supply default handlers too. */
__attribute__((section(".vectors"),used))
const uintptr_t vectors[16+43] = {
    [0]=(uintptr_t)&_stack,[1]=(uintptr_t)reset,[2 ... 58]=(uintptr_t)halt
};
