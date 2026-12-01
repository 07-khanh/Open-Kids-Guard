"""Single frozen executable: SCM service, admin CLI tools, or interactive companion."""
import sys


def main():
    if '--companion' in sys.argv:
        sys.argv.remove('--companion')
        from agent.child_tray import main as companion
        companion()
    elif len(sys.argv) > 1 and sys.argv[1] in {'enroll', '--enroll'}:
        from agent.enroll import main as enroll
        raise SystemExit(enroll(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'trust', '--trust'}:
        from agent.trust import main as trust
        raise SystemExit(trust(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'recover', '--recover'}:
        from agent.local_recovery import main as recover
        raise SystemExit(recover(sys.argv[2:]))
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
