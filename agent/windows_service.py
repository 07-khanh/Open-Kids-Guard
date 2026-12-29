"""pywin32 SCM wrapper. The interactive companion runs in a separate process."""
import asyncio
import os
import threading
import sys
from pathlib import Path

# SCM imports the class by its source path, independent of its working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def request_service_stop(loop, task, stop_requested):
    """Thread-safely signal service cancellation without failing on closed loops."""
    stop_requested.set()
    if loop is not None and task is not None and not loop.is_closed():
        try:
            loop.call_soon_threadsafe(task.cancel)
        except RuntimeError:
            pass


ERROR_SERVICE_SPECIFIC_ERROR = 1066


def service_failure_exit_codes(exc) -> tuple[int, int] | None:
    """Return (win32_exit_code, service_exit_code) for unexpected service failures.

    Returns None for intentional NT1 VisibilityUnavailable stops so the service stops
    cleanly without reporting a crash error code or triggering SCM recovery loops.
    """
    from agent.enforcement_worker import VisibilityUnavailable
    if isinstance(exc, VisibilityUnavailable):
        return None
    return (ERROR_SERVICE_SPECIFIC_ERROR, 1)


def report_service_failure(exc, tracker, *, data_dir, log_error):
    """Write protected startup diagnostics and emit a safe Event Log message."""
    try:
        summary, log_path = tracker.record_failure(exc, data_dir=data_dir)
    except Exception:
        summary = f'OGK-Agent stopped at stage={getattr(tracker, "stage", "unknown")}: {type(exc).__name__}'
        log_path = None
    log_error(summary)
    return summary, log_path


if os.name == 'nt':
    import win32service
    import win32serviceutil

    class OGKAgentService(win32serviceutil.ServiceFramework):
        _svc_name_ = 'OGKAgentService'
        _svc_display_name_ = 'OGK-Agent — Visible Child Support Service'
        _svc_description_ = 'Parent-authorized policy service; stops when the visible companion is unavailable.'
        _svc_reg_class_ = str(Path(__file__).resolve().with_suffix('')) + '.OGKAgentService'
        if getattr(sys, 'frozen', False):
            _exe_name_ = sys.executable
            _svc_reg_class_ = 'agent.windows_service.OGKAgentService'

        def __init__(self, args):
            super().__init__(args)
            self.loop = self.task = None
            self.stop_requested = threading.Event()

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            request_service_stop(self.loop, self.task, self.stop_requested)

        def SvcShutdown(self):
            # Register SERVICE_ACCEPT_SHUTDOWN so Windows OS reboot/shutdown flushes
            # counters/intervals and restores DNS settings cleanly before exit.
            self.SvcStop()

        def SvcDoRun(self):
            from agent.startup_diagnostics import StartupTracker
            tracker = StartupTracker('service_init')
            data_dir = Path(os.environ.get('ProgramData', r'C:\ProgramData')) / 'OGK-Agent'
            try:
                tracker.mark('import_service_modules')
                from agent.service_cli import run
                from agent.service_platform import data_directory
                data_dir = data_directory()
                async def serve():
                    self.loop, self.task = asyncio.get_running_loop(), asyncio.current_task()
                    if not self.stop_requested.is_set():
                        await run(data_dir / 'service.json', service_mode=True, tracker=tracker)
                asyncio.run(serve())
            except asyncio.CancelledError:
                pass
            except (Exception, SystemExit) as exc:
                import servicemanager
                summary, _ = report_service_failure(exc, tracker, data_dir=data_dir, log_error=servicemanager.LogErrorMsg)
                exit_codes = service_failure_exit_codes(exc)
                if exit_codes is not None:
                    win32_code, svc_code = exit_codes
                    try:
                        self.ReportServiceStatus(
                            win32service.SERVICE_STOPPED,
                            win32ExitCode=win32_code,
                            svcExitCode=svc_code,
                        )
                    except Exception:
                        pass
                    # Re-raise only the redacted summary so pywin32's host preserves
                    # non-zero exit status without leaking raw secrets to Event Viewer.
                    raise RuntimeError(summary) from None


def main():
    if os.name != 'nt':
        raise OSError('Windows SCM requires pywin32 on Windows')
    win32serviceutil.HandleCommandLine(OGKAgentService)


if __name__ == '__main__':
    main()
