// Internship Showcase.app: what runs when you open it, if it was built with the
// app window (deploy/make-mac-app.sh fills in the paths and port, and compiles it).
//
// It runs main.py --window inside this very program. That matters: macOS gives
// access to Documents or Downloads to the program that asks. A shell script here
// would make that program Apple's bash, and permission given to this app would
// never apply. Closing the window or quitting (Cmd-Q) stops the server. Output
// goes to ~/Library/Logs/Internship Showcase.log (Console.app shows it).

#include <CoreFoundation/CoreFoundation.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define PROJECT "__PROJECT__"
#define PYTHON "__PYTHON__"
#define PORT "__PORT__"

static int fail(const char *message) {
    CFStringRef text = CFStringCreateWithCString(NULL, message, kCFStringEncodingUTF8);
    CFOptionFlags answer;
    fprintf(stderr, "%s\n", message);
    CFUserNotificationDisplayAlert(0, kCFUserNotificationStopAlertLevel, NULL, NULL, NULL,
                                   CFSTR("Internship Showcase"), text, NULL, NULL, NULL, &answer);
    return 1;
}

static int has(const char *folder, const char *name) {
    char path[PATH_MAX];
    snprintf(path, sizeof path, "%s/%s", folder, name);
    return access(path, F_OK) == 0;
}

int main(void) {
    char path[PATH_MAX], here[PATH_MAX], project[PATH_MAX] = PROJECT;
    uint32_t size = sizeof path;

    // The folder this app sits in, if that's the project; otherwise the one it was built in.
    if (_NSGetExecutablePath(path, &size) == 0 && realpath(path, here)) {
        for (int i = 0; i < 4; i++) {   // up from X.app/Contents/MacOS/program
            char up[PATH_MAX];
            strlcpy(up, here, sizeof up);
            strlcpy(here, dirname(up), sizeof here);
        }
        if (has(here, "main.py") && has(here, "showcase")) strlcpy(project, here, sizeof project);
    }

    snprintf(path, sizeof path, "%s/Library/Logs/Internship Showcase.log", getenv("HOME") ?: "");
    int out = open(path, O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (out >= 0) {
        dup2(out, 1);
        dup2(out, 2);
        close(out);
    }
    time_t now = time(NULL);
    fprintf(stderr, "--- started %s", ctime(&now));

    // Opening a file makes macOS ask for the folder if it needs to, and waits for the answer.
    snprintf(path, sizeof path, "%s/main.py", project);
    int file = open(path, O_RDONLY);
    if (file < 0 && (errno == EPERM || errno == EACCES))
        return fail("macOS isn't letting this app read its project folder. In System Settings, Privacy & Security, "
                    "Files and Folders, turn on the folder under Internship Showcase, then open the app again.");
    if (file < 0)
        return fail("Couldn't find the Internship Showcase folder. Run deploy/make-mac-app.sh again from the project folder.");
    close(file);

    snprintf(path, sizeof path, "%s/.venv/bin/python", project);
    if (access(path, X_OK) != 0)
        return fail("Python isn't set up in the project folder. See Install in its README.");
    setenv("__PYVENV_LAUNCHER__", path, 1);   // how a Mac's Python is told which .venv it's in
    setenv("SHOWCASE_APP", "1", 1);

    void *python = dlopen(PYTHON, RTLD_NOW | RTLD_GLOBAL);
    int (*run)(int, char **) = python ? (int (*)(int, char **))dlsym(python, "Py_BytesMain") : NULL;
    if (!run || chdir(project) != 0)
        return fail("Couldn't start Python. If you updated it, run deploy/make-mac-app.sh again.");
    char *args[] = {path, "main.py", "--window", "--port", PORT, NULL};
    return run(5, args);
}
