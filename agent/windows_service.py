"""pywin32 SCM wrapper. The interactive companion runs in a separate process."""
import asyncio
import os
import threading
import sys
from pathlib import Path

# SCM imports the class by its source path, independent of its working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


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
            self.stop_requested.set()
            if self.loop and self.task:
                self.loop.call_soon_threadsafe(self.task.cancel)

        def SvcDoRun(self):
            from agent.service_cli import run
            from agent.service_platform import data_directory
            async def serve():
                self.loop, self.task = asyncio.get_running_loop(), asyncio.current_task()
                if not self.stop_requested.is_set():
                    await run(data_directory() / 'service.json', service_mode=True)
            try:
                asyncio.run(serve())
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                import servicemanager
                servicemanager.LogErrorMsg('OGK-Agent stopped: ' + type(exc).__name__)


def main():
    if os.name != 'nt':
        raise OSError('Windows SCM requires pywin32 on Windows')
    win32serviceutil.HandleCommandLine(OGKAgentService)


if __name__ == '__main__':
    main()
