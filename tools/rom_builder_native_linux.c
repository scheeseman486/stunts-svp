/* Linux startup and cleanup. The Python entry point owns ZIP and ROM handling. */
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <ftw.h>
#include <getopt.h>
#include <limits.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/auxv.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

static volatile sig_atomic_t worker;

static void forward_signal(int signal_number)
{
    if (worker > 0)
        kill(-worker, signal_number);
}

static uint64_t little_endian(const unsigned char *bytes, size_t size)
{
    uint64_t value = 0;
    while (size)
        value = (value << 8) | bytes[--size];
    return value;
}

static int unpack_file(FILE *image, char *path, uint64_t size, mode_t mode)
{
    unsigned char buffer[32768];
    for (char *slash = path + 1; (slash = strchr(slash, '/')); ++slash) {
        *slash = 0;
        int result = mkdir(path, 0700);
        *slash = '/';
        if (result < 0 && errno != EEXIST)
            return -1;
    }
    FILE *output = fopen(path, "wbx");
    if (!output)
        return -1;
    int failed = 0;
    while (size) {
        size_t count = size < sizeof(buffer) ? (size_t)size : sizeof(buffer);
        if (fread(buffer, 1, count, image) != count ||
            fwrite(buffer, 1, count, output) != count) {
            failed = 1;
            break;
        }
        size -= count;
    }
    if (fchmod(fileno(output), mode) != 0)
        failed = 1;
    if (fclose(output) != 0)
        failed = 1;
    return failed ? -1 : 0;
}

static int unpack_bootstrap(const char *self, const char *work)
{
    FILE *image = fopen(self, "rb");
    if (!image)
        return -1;
    int result = -1;
    unsigned char footer[16], record[16];
    char path[PATH_MAX];
    size_t prefix = strlen(work);
    if (fseeko(image, -(off_t)sizeof(footer), SEEK_END) != 0 ||
        fread(footer, 1, sizeof(footer), image) != sizeof(footer) ||
        memcmp(footer, "STUNTS01", 8) != 0 ||
        fseeko(image, (off_t)little_endian(footer + 8, 8), SEEK_SET) != 0)
        goto done;

    memcpy(path, work, prefix);
    path[prefix++] = '/';
    while (fread(record, 1, sizeof(record), image) == sizeof(record)) {
        size_t length = (size_t)little_endian(record, 4);
        if (length == 0) {
            result = 0;
            break;
        }
        if (length >= sizeof(path) - prefix ||
            fread(path + prefix, 1, length, image) != length)
            break;
        path[prefix + length] = 0;
        const char *name = path + prefix;
        if (*name == '/' || memchr(name, 0, length) || strstr(name, "..") ||
            unpack_file(image, path, little_endian(record + 8, 8),
                        (mode_t)little_endian(record + 4, 4) & 0700) != 0)
            break;
    }

done:
    fclose(image);
    return result;
}

static int remove_entry(const char *path, const struct stat *info, int type,
                        struct FTW *walk)
{
    (void)info;
    (void)type;
    (void)walk;
    return remove(path);
}

static int start_builder(const char *work, const char *self,
                         const char *input, const char *output, const char *region, int gui)
{
    if (signal(SIGINT, forward_signal) == SIG_ERR ||
        signal(SIGTERM, forward_signal) == SIG_ERR)
        return 1;
    pid_t child = fork();
    if (child < 0) {
        perror("Starting build");
        return 1;
    }
    if (child == 0) {
        setpgid(0, 0);
        char loader[PATH_MAX], library[PATH_MAX], prefix[PATH_MAX];
        char python[PATH_MAX], bootstrap[PATH_MAX], bin[PATH_MAX];
        snprintf(prefix, sizeof(prefix), "%s/usr", work);
        snprintf(bin, sizeof(bin), "%s/usr/bin", work);
        snprintf(library, sizeof(library), "%s/usr/lib", work);
        snprintf(loader, sizeof(loader), "%s/usr/lib/ld-linux-x86-64.so.2", work);
        snprintf(python, sizeof(python), "%s/usr/bin/python3", work);
        snprintf(bootstrap, sizeof(bootstrap), "%s/rom_builder_bootstrap.py", work);
        const char *desktop[] = {"DISPLAY", "XAUTHORITY", "HOME", "XDG_RUNTIME_DIR", "TMPDIR"};
        char *saved[sizeof(desktop) / sizeof(*desktop)] = {0};
        if (gui) {
            for (size_t i = 0; i < sizeof(desktop) / sizeof(*desktop); ++i) {
                const char *value = getenv(desktop[i]);
                if (value && !(saved[i] = strdup(value)))
                    _exit(1);
            }
        }
        if (clearenv() ||
            setenv("PATH", bin, 1) || setenv("PYTHONHOME", prefix, 1) ||
            setenv("LD_LIBRARY_PATH", library, 1) || setenv("LC_ALL", "C", 1) ||
            setenv("HOME", work, 1) || setenv("TMPDIR", work, 1) ||
            setenv("PYTHONDONTWRITEBYTECODE", "1", 1) || setenv("PYTHONUTF8", "1", 1) ||
            setenv("OMP_NUM_THREADS", "1", 1) || setenv("OPENBLAS_NUM_THREADS", "1", 1)) {
            perror("Preparing bundled build environment");
            _exit(1);
        }
        if (gui) {
            for (size_t i = 0; i < sizeof(desktop) / sizeof(*desktop); ++i) {
                if (saved[i] && setenv(desktop[i], saved[i], 1))
                    _exit(1);
                free(saved[i]);
            }
            execl(loader, loader, "--inhibit-cache", python, bootstrap, work, self, "--gui", (char *)NULL);
        } else {
            execl(loader, loader, "--inhibit-cache", python, bootstrap, work, self,
                  input, output, region, (char *)NULL);
        }
        perror("Starting bundled Python");
        _exit(1);
    }
    setpgid(child, child);
    worker = child;
    int status;
    pid_t finished;
    do {
        finished = waitpid(child, &status, 0);
    } while (finished < 0 && errno == EINTR);
    worker = 0;
    if (finished < 0)
        return 1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}

static void usage(void)
{
    puts("Usage: stunts-rom-builder [--region auto|ntsc-u|pal|ntsc-j] <Stunts files> [output.bin]");
#ifdef STUNTS_APPIMAGE
    puts("Run without arguments or with --gui to open the graphical builder.");
#endif
    puts("When you select a floppy image, the builder checks its folder for the other disks.");
}

int main(int argc, char **argv)
{
    const struct option options[] = {
        {"region", required_argument, NULL, 'r'},
        {"help", no_argument, NULL, 'h'},
#ifdef STUNTS_APPIMAGE
        {"gui", no_argument, NULL, 'g'},
#endif
        {NULL, 0, NULL, 0}
    };
    const char *region = "auto";
#ifdef STUNTS_APPIMAGE
    int gui = argc == 1 || (argc == 2 && !strcmp(argv[1], "--gui"));
#else
    int gui = 0;
#endif
    int option;
    while (!gui && (option = getopt_long(argc, argv, "h", options, NULL)) != -1) {
        if (option == 'h') {
            usage();
            return 0;
        }
        if (option != 'r') {
            usage();
            return 2;
        }
        region = optarg;
    }
    if (!gui && (argc - optind < 1 || argc - optind > 2)) {
        usage();
        return 2;
    }
    if (strcmp(region, "auto") && strcmp(region, "ntsc-u") &&
        strcmp(region, "pal") && strcmp(region, "ntsc-j")) {
        fprintf(stderr, "Unknown ROM region: %s\n", region);
        usage();
        return 2;
    }
    const char *executed = (const char *)getauxval(AT_EXECFN);
    char *self = realpath(executed ? executed : argv[0], NULL);
    if (!self) {
        perror("Finding the builder executable");
        return 1;
    }

    const char *temp = getenv("TMPDIR");
    char work[900];
    int length = snprintf(work, sizeof(work), "%s/stunts-builder.XXXXXX",
                          temp && *temp ? temp : "/tmp");
    if (length < 0 || (size_t)length >= sizeof(work) || work[0] != '/' || strpbrk(work, ";:$") ||
        !mkdtemp(work)) {
        fputs("Cannot create a build workspace. Set TMPDIR to a writable absolute directory.\n", stderr);
        free(self);
        return 1;
    }
    int result = 1;
    if (unpack_bootstrap(self, work) == 0)
        result = start_builder(work, self, gui ? NULL : argv[optind],
                               argc - optind == 2 ? argv[optind + 1] : "stunts-svp-h40-menus.bin",
                               region, gui);
    else
        fputs("Could not unpack the bundled Python runtime. Check the executable and available disk space.\n",
              stderr);
    nftw(work, remove_entry, 32, FTW_DEPTH | FTW_PHYS);
    free(self);
    return result;
}
