/*
 * Smallest Windows service: does nothing until it is asked to stop.
 * Build: x86_64-w64-mingw32-gcc -Os -s -static -o files/wcr-service-demo.exe service.c
 */
#include <windows.h>

#define SERVICE_NAME "wcr-service-demo"

static SERVICE_STATUS status = { .dwServiceType = SERVICE_WIN32_OWN_PROCESS };
static SERVICE_STATUS_HANDLE status_handle;
static HANDLE stop_event;

static void report(DWORD state)
{
    status.dwCurrentState = state;
    status.dwControlsAccepted = state == SERVICE_RUNNING ? SERVICE_ACCEPT_STOP : 0;
    SetServiceStatus(status_handle, &status);
}

static void WINAPI on_control(DWORD control)
{
    if (control == SERVICE_CONTROL_STOP) {
        report(SERVICE_STOP_PENDING);
        SetEvent(stop_event);
    }
}

static void WINAPI service_main(DWORD argc, LPSTR *argv)
{
    (void)argc;
    (void)argv;
    status_handle = RegisterServiceCtrlHandlerA(SERVICE_NAME, on_control);
    if (!status_handle)
        return;
    stop_event = CreateEventA(NULL, TRUE, FALSE, NULL);
    report(SERVICE_RUNNING);
    WaitForSingleObject(stop_event, INFINITE);
    report(SERVICE_STOPPED);
}

int main(void)
{
    SERVICE_TABLE_ENTRYA table[] = { { (LPSTR)SERVICE_NAME, service_main }, { NULL, NULL } };

    return StartServiceCtrlDispatcherA(table) ? 0 : 1;
}
