"""Single frozen executable: SCM service or interactive companion, never both."""
import sys


def main():
    if '--companion' in sys.argv:
        sys.argv.remove('--companion')
        from agent.child_tray import main as companion
        companion()
    elif len(sys.argv) == 1:
        import servicemanager
        from agent.windows_service import OGKAgentService
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(OGKAgentService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        from agent.windows_service import main as service
        service()


if __name__ == '__main__':
    main()
