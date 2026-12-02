#include "legacy.h"
void *memcpy(void *destination, const void *source, __SIZE_TYPE__ length) {
    unsigned char *d = destination;
    const unsigned char *s = source;
    while (length--)
        *d++ = *s++;
    return destination;
}
void *memset(void *destination, int value, __SIZE_TYPE__ length) {
    unsigned char *d = destination;
    while (length--)
        *d++ = value;
    return destination;
}
void *__fmemcpy(void *destination, const void *source, legacy_u16 length) {
    return memcpy(destination, source, length);
}

void *_memcpy(void *destination, const void *source, legacy_u16 length) {
    return memcpy(destination, source, length);
}
/* SCENE_CPU_BEGIN */
#ifndef SCENE_CPU_REFERENCE
#ifdef STUNTS_COMPLETION_SERVICE
/* Standalone probes have no renderer; the playable foreground supplies the
   strong, bounded implementation without changing any simulation state. */
__attribute__((weak)) void stunts_completion_service(void) {}
#endif
#else /* SCENE_CPU_REFERENCE */

#endif /* SCENE_CPU_REFERENCE */
/* SCENE_CPU_END */
