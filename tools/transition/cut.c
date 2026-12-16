/* Only in the first, interrupted apply. Block in dpkg itself, immediately
 * after it publishes the installed record. Tailing dpkg.log or a status pipe
 * can race ahead into another configure, or stop before the journal rename. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Once dpkg has loaded this library, keep it out of maintainer scripts. */
__attribute__((constructor)) static void init(void)
{
    if (strcmp(program_invocation_short_name, "dpkg") == 0)
        unsetenv("LD_PRELOAD");
}

static void installed(const char *path)
{
    static const char record[] = "Package: handtop-keyring\nStatus: install ok installed\n";
    const char *marker = getenv("HANDTOP_CUT");
    if (!marker)
        return;
    char buf[sizeof(record) - 1];
    int fd = open(path, O_RDONLY | O_NOFOLLOW);
    if (fd < 0)
        _exit(125);
    ssize_t n = read(fd, buf, sizeof buf);
    close(fd);
    if (n != sizeof buf || memcmp(buf, record, sizeof buf))
        return;
    fd = open(marker, O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW, 0600);
    if (fd < 0 || write(fd, path, strlen(path)) != (ssize_t)strlen(path))
        _exit(125);
    close(fd);
    /* The supervisor stops the whole private PID namespace. Never return
     * to apt for an in-process retry or allow another dpkg operation. */
    for (;;)
        pause();
}

int rename(const char *old, const char *new)
{
    int (*next)(const char *, const char *) = dlsym(RTLD_NEXT, "rename");
    if (!next)
        _exit(125);
    int rc = next(old, new);
    int saved = errno;
    if (rc == 0 && strstr(old, "/updates/tmp.i") && strstr(new, "/updates/"))
        installed(new);
    errno = saved;
    return rc;
}
