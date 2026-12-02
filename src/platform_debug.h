#ifndef STUNTS_SVP_PLATFORM_DEBUG_H
#define STUNTS_SVP_PLATFORM_DEBUG_H
/* The linker reserves E000..FFFF of work RAM for the downward-growing stack. */
void stack_monitor_init(void);
void stack_monitor_check(void);
#endif
