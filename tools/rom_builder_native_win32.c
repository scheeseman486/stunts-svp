/* Windows startup and cleanup. The shared Python bootstrap owns the ZIP. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <fcntl.h>
#include <io.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

#define PATH_CAPACITY 4096

static HANDLE build_job;

static int valid_handle(HANDLE handle)
{
    return handle && handle != INVALID_HANDLE_VALUE;
}

static void bind_stream(DWORD stream, int fd)
{
    HANDLE copy;
    HANDLE source = GetStdHandle(stream);
    HANDLE process = GetCurrentProcess();
    if (valid_handle(source) &&
        DuplicateHandle(process, source, process, &copy, 0, TRUE, DUPLICATE_SAME_ACCESS)) {
        int opened = _open_osfhandle((intptr_t)copy, _O_TEXT);
        if (opened < 0)
            CloseHandle(copy);
        else if (opened != fd) {
            _dup2(opened, fd);
            _close(opened);
        }
    }
}

static void connect_console(void)
{
    if (!valid_handle(GetStdHandle(STD_OUTPUT_HANDLE)) ||
        !valid_handle(GetStdHandle(STD_ERROR_HANDLE)))
        AttachConsole(ATTACH_PARENT_PROCESS);
    bind_stream(STD_OUTPUT_HANDLE, 1);
    bind_stream(STD_ERROR_HANDLE, 2);
}

static void launch_error(int gui, const wchar_t *message)
{
    if (gui)
        MessageBoxW(NULL, message, L"Stunts SVP ROM Builder", MB_OK | MB_ICONERROR);
    else
        fwprintf(stderr, L"%ls\n", message);
}

static BOOL WINAPI interrupt_build(DWORD event)
{
    if (event != CTRL_C_EVENT && event != CTRL_BREAK_EVENT)
        return FALSE;
    if (build_job)
        TerminateJobObject(build_job, 130);
    return TRUE;
}

static int join_path(wchar_t *output, const wchar_t *base, const wchar_t *name)
{
    return swprintf(output, PATH_CAPACITY, L"%ls\\%ls", base, name) >= 0;
}

static int make_parents(wchar_t *path, size_t start)
{
    for (wchar_t *part = path + start; *part; ++part) {
        if (*part != L'/')
            continue;
        *part = 0;
        if (!CreateDirectoryW(path, NULL) && GetLastError() != ERROR_ALREADY_EXISTS)
            return 0;
        *part = L'\\';
    }
    return 1;
}

static uint64_t number(const unsigned char *data, unsigned size)
{
    uint64_t value = 0;
    while (size)
        value = (value << 8) | data[--size];
    return value;
}

static int copy_member(FILE *source, const wchar_t *path, uint64_t size)
{
    HANDLE target = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_NEW,
                                 FILE_ATTRIBUTE_NORMAL, NULL);
    if (target == INVALID_HANDLE_VALUE)
        return 0;
    char buffer[65536];
    int ok = 1;
    while (size) {
        size_t chunk = size < sizeof(buffer) ? (size_t)size : sizeof(buffer);
        DWORD written;
        if (fread(buffer, 1, chunk, source) != chunk ||
            !WriteFile(target, buffer, (DWORD)chunk, &written, NULL) || written != chunk) {
            ok = 0;
            break;
        }
        size -= chunk;
    }
    return CloseHandle(target) && ok;
}

static int unpack_bootstrap(const wchar_t *self, const wchar_t *work)
{
    FILE *source = _wfopen(self, L"rb");
    if (!source)
        return 0;
    unsigned char record[16];
    int ok = 0;
    if (_fseeki64(source, -16, SEEK_END))
        goto done;
    long long limit = _ftelli64(source);
    if (limit < 16 || fread(record, 1, 16, source) != 16 ||
        number(record, 8) != UINT64_C(0x313053544e555453))
        goto done;
    uint64_t offset = number(record + 8, 8);
    if (offset > (uint64_t)limit - 16 || _fseeki64(source, (long long)offset, SEEK_SET))
        goto done;
    while (fread(record, 1, 16, source) == 16) {
        uint64_t count = number(record, 4), size = number(record + 8, 8);
        if (count == 0) {
            ok = size == 0;
            break;
        }
        char name[512];
        long long position = _ftelli64(source);
        if (position < 0 || position > limit || count >= sizeof(name) ||
            count + 16 > (uint64_t)(limit - position) ||
            size > (uint64_t)(limit - position) - count - 16 ||
            fread(name, 1, (size_t)count, source) != count)
            break;
        name[count] = 0;
        wchar_t member[512], path[PATH_CAPACITY];
        int chars = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, name, -1,
                                        member, 512);
        if (!chars || member[0] == L'/' || wcschr(member, L'\\') ||
            wcschr(member, L':') || wcsstr(member, L"..") ||
            !join_path(path, work, member) ||
            !make_parents(path, wcslen(work) + 1) ||
            !copy_member(source, path, size))
            break;
    }

done:
    fclose(source);
    return ok;
}

static void remove_workspace(const wchar_t *work)
{
    wchar_t path[PATH_CAPACITY];
    if (!join_path(path, work, L"*"))
        return;
    WIN32_FIND_DATAW entry;
    HANDLE search = FindFirstFileW(path, &entry);
    if (search != INVALID_HANDLE_VALUE) {
        do {
            if (!wcscmp(entry.cFileName, L".") || !wcscmp(entry.cFileName, L"..") ||
                !join_path(path, work, entry.cFileName))
                continue;
            if (entry.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
                if (entry.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT)
                    RemoveDirectoryW(path);
                else
                    remove_workspace(path);
            } else {
                if (entry.dwFileAttributes & FILE_ATTRIBUTE_READONLY)
                    SetFileAttributesW(path, FILE_ATTRIBUTE_NORMAL);
                DeleteFileW(path);
            }
        } while (FindNextFileW(search, &entry));
        FindClose(search);
    }
    RemoveDirectoryW(work);
}

static int make_workspace(wchar_t *work)
{
    wchar_t temp[PATH_CAPACITY];
    DWORD length = GetTempPathW(PATH_CAPACITY, temp);
    if (!length || length >= PATH_CAPACITY)
        return 0;
    for (unsigned attempt = 0; attempt != 16; ++attempt) {
        unsigned long random[2];
        if (BCryptGenRandom(NULL, (PUCHAR)random, sizeof(random),
                            BCRYPT_USE_SYSTEM_PREFERRED_RNG) != 0 ||
            swprintf(work, PATH_CAPACITY, L"%lsstunts-%08lx%08lx", temp,
                     random[0], random[1]) < 0)
            return 0;
        if (CreateDirectoryW(work, NULL))
            return 1;
        if (GetLastError() != ERROR_ALREADY_EXISTS)
            return 0;
    }
    return 0;
}

/* Quote argv for the Windows C runtime, including runs of backslashes. */
static wchar_t *command_line(const wchar_t *const *args, size_t count)
{
    size_t capacity = 1;
    for (size_t i = 0; i < count; ++i)
        capacity += 2 * wcslen(args[i]) + 3;
    if (capacity > 32767)
        return NULL;
    wchar_t *line = malloc(capacity * sizeof(*line));
    if (!line)
        return NULL;
    wchar_t *out = line;
    for (size_t i = 0; i < count; ++i) {
        size_t slashes = 0;
        if (i)
            *out++ = L' ';
        *out++ = L'"';
        for (const wchar_t *c = args[i]; ; ++c) {
            if (*c == L'\\') {
                ++slashes;
                continue;
            }
            if (*c == L'"' || !*c) {
                for (size_t n = 0; n < slashes; ++n)
                    *out++ = L'\\';
            }
            for (size_t n = 0; n < slashes; ++n)
                *out++ = L'\\';
            slashes = 0;
            if (!*c)
                break;
            if (*c == L'"')
                *out++ = L'\\';
            *out++ = *c;
        }
        *out++ = L'"';
    }
    *out = 0;
    return line;
}

static int run_builder(const wchar_t *work, const wchar_t *self,
                       const wchar_t *input, const wchar_t *output, const wchar_t *region,
                       int gui)
{
    wchar_t python[PATH_CAPACITY], bootstrap[PATH_CAPACITY], bin[PATH_CAPACITY];
    wchar_t packages[PATH_CAPACITY];
    if (!join_path(python, work, gui ? L"windows\\pythonw.exe" : L"windows\\python.exe") ||
        !join_path(bootstrap, work, L"rom_builder_bootstrap.py") ||
        !join_path(bin, work, L"windows") ||
        !join_path(packages, bin, L"site-packages") ||
        !SetEnvironmentVariableW(L"PATH", bin) ||
        !SetEnvironmentVariableW(L"PYTHONHOME", bin) ||
        !SetEnvironmentVariableW(L"PYTHONPATH", packages) ||
        !SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1") ||
        !SetEnvironmentVariableW(L"PYTHONUTF8", L"1") ||
        !SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1") ||
        !SetEnvironmentVariableW(L"OMP_NUM_THREADS", L"1") ||
        !SetEnvironmentVariableW(L"OPENBLAS_NUM_THREADS", L"1") ||
        (!gui && (!SetEnvironmentVariableW(L"TEMP", work) ||
                  !SetEnvironmentVariableW(L"TMP", work))))
        return 1;

    const wchar_t *args[] = {python, bootstrap, work, self, gui ? L"--gui" : input, output, region};
    wchar_t *line = command_line(args, gui ? 5 : sizeof(args) / sizeof(*args));
    if (!line)
        return 1;
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process;
    startup.cb = sizeof(startup);
    DWORD flags = gui ? 0 : CREATE_SUSPENDED | BELOW_NORMAL_PRIORITY_CLASS;
    int has_console = !gui && GetConsoleCP() != 0;
    if (!gui) {
        startup.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
        startup.hStdError = GetStdHandle(STD_ERROR_HANDLE);
        startup.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
        if (valid_handle(startup.hStdOutput) && valid_handle(startup.hStdError))
            startup.dwFlags |= STARTF_USESTDHANDLES;
        if (!has_console)
            flags |= CREATE_NO_WINDOW;
    }
    BOOL started = CreateProcessW(python, line, NULL, NULL, TRUE,
                                  flags,
                                  NULL, NULL, &startup, &process);
    free(line);
    if (!started) {
        wchar_t message[128];
        swprintf(message, 128, L"Could not start bundled Python (Windows error %lu).", GetLastError());
        launch_error(gui, message);
        return 1;
    }

    DWORD code = 1;
    if (gui) {
        if (WaitForSingleObject(process.hProcess, INFINITE) == WAIT_OBJECT_0)
            GetExitCodeProcess(process.hProcess, &code);
        CloseHandle(process.hThread);
        CloseHandle(process.hProcess);
        return (int)code;
    }

    DWORD_PTR available, system;
    if (GetProcessAffinityMask(process.hProcess, &available, &system) && available)
        SetProcessAffinityMask(process.hProcess, available & (0 - available));
    build_job = CreateJobObjectW(NULL, NULL);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (build_job &&
        SetInformationJobObject(build_job, JobObjectExtendedLimitInformation, &limits, sizeof(limits)) &&
        AssignProcessToJobObject(build_job, process.hProcess) &&
        (!has_console || SetConsoleCtrlHandler(interrupt_build, TRUE))) {
        ResumeThread(process.hThread);
        if (WaitForSingleObject(process.hProcess, INFINITE) == WAIT_OBJECT_0)
            GetExitCodeProcess(process.hProcess, &code);
        if (has_console)
            SetConsoleCtrlHandler(interrupt_build, FALSE);
    } else {
        wchar_t message[128];
        swprintf(message, 128, L"Could not start the isolated builder (Windows error %lu).",
                 GetLastError());
        launch_error(gui, message);
        TerminateProcess(process.hProcess, 1);
        WaitForSingleObject(process.hProcess, INFINITE);
    }
    if (build_job)
        CloseHandle(build_job);
    build_job = NULL;
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    return (int)code;
}

static void usage(void)
{
    puts("Usage: stunts-rom-builder.exe [--region auto|ntsc-u|pal|ntsc-j] <Stunts files> [output.bin]");
    puts("Run without arguments or with --gui to open the graphical builder.");
    puts("When you select a floppy image, the builder checks its folder for the other disks.");
}

int wmain(int argc, wchar_t **argv)
{
    int gui = argc == 1 || (argc == 2 && !wcscmp(argv[1], L"--gui"));
    if (!gui)
        connect_console();
    const wchar_t *region = L"auto", *paths[2] = {NULL, NULL};
    int count = 0, options = 1;
    for (int i = 1; !gui && i < argc; ++i) {
        if (options && (!wcscmp(argv[i], L"--help") || !wcscmp(argv[i], L"-h"))) {
            usage();
            return 0;
        }
        if (options && !wcscmp(argv[i], L"--")) {
            options = 0;
        } else if (options && !wcscmp(argv[i], L"--region") && i + 1 < argc) {
            region = argv[++i];
        } else if (options && !wcsncmp(argv[i], L"--region=", 9)) {
            region = argv[i] + 9;
        } else if (count < 2 && (!options || argv[i][0] != L'-')) {
            paths[count++] = argv[i];
        } else {
            usage();
            return 2;
        }
    }
    if (!gui && (!count || (wcscmp(region, L"auto") && wcscmp(region, L"pal") &&
                            wcscmp(region, L"ntsc-u") && wcscmp(region, L"ntsc-j")))) {
        usage();
        return 2;
    }

    wchar_t self[PATH_CAPACITY], work[PATH_CAPACITY];
    DWORD length = GetModuleFileNameW(NULL, self, PATH_CAPACITY);
    if (!length || length >= PATH_CAPACITY || !make_workspace(work)) {
        launch_error(gui, L"Could not create a temporary build workspace. Check TEMP and TMP.");
        return 1;
    }
    int code = 1;
    if (unpack_bootstrap(self, work))
        code = run_builder(work, self, paths[0],
                           count == 2 ? paths[1] : L"stunts-svp-h40-menus.bin", region, gui);
    else
        launch_error(gui, L"Could not unpack the bundled Python runtime.");
    remove_workspace(work);
    return code;
}
