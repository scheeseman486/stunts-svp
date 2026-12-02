/* Preserve glibc qsort tie order in the Windows-hosted m68k GCC passes. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef int (__cdecl *compare_fn)(const void *, const void *);

static void merge_sort(unsigned char *base, unsigned char *work,
                       size_t count, size_t size, compare_fn compare)
{
    if (count < 2)
        return;
    size_t middle = count / 2;
    merge_sort(base, work, middle, size, compare);
    merge_sort(base + middle * size, work, count - middle, size, compare);
    size_t left = 0, right = middle, out = 0;
    while (left < middle && right < count) {
        size_t index = compare(base + left * size, base + right * size) <= 0
                     ? left++ : right++;
        memcpy(work + out++ * size, base + index * size, size);
    }
    if (left < middle)
        memcpy(work + out * size, base + left * size, (middle - left) * size);
    else
        memcpy(work + out * size, base + right * size, (count - right) * size);
    memcpy(base, work, count * size);
}

void __cdecl __wrap_qsort(void *base, size_t count, size_t size, compare_fn compare)
{
    if (count < 2 || !size)
        return;
    if (count > SIZE_MAX / size)
        abort();
    unsigned char *work = malloc(count * size);
    if (!work)
        abort();
    merge_sort(base, work, count, size, compare);
    free(work);
}

void (__cdecl *__wrap___imp_qsort)(void *, size_t, size_t, compare_fn) = __wrap_qsort;
