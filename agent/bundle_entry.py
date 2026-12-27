"""Single frozen executable: SCM service, admin CLI tools, or interactive companion."""
import sys


def main():
    if '--companion' in sys.argv:
        sys.argv.remove('--companion')
        from agent.child_tray import main as companion
        companion()
    elif len(sys.argv) > 1 and sys.argv[1] in {'setup', '--setup'}:
        from agent.setup_wizard import main as setup_wizard
        raise SystemExit(setup_wizard(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'health-check', '--health-check'}:
        from agent.health_check import main as health_check
        raise SystemExit(health_check(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'maintenance', '--maintenance'}:
        from agent.maintenance_gui import main as maintenance_gui
        raise SystemExit(maintenance_gui(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'extension-guide', '--extension-guide'}:
        from agent.extension_guide import main as extension_guide
        raise SystemExit(extension_guide(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'enroll', '--enroll'}:
        from agent.enroll import main as enroll
        raise SystemExit(enroll(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'trust', '--trust'}:
        from agent.trust import main as trust
        raise SystemExit(trust(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'recover', '--recover'}:
        from agent.local_recovery import main as recover
        raise SystemExit(recover(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'self-check', '--self-check'}:
        from agent.bundle_check import main as self_check
        raise SystemExit(self_check(sys.argv[2:]))
    elif len(sys.argv) > 1 and sys.argv[1] in {'diagnostic', '--diagnostic'}:
        args = sys.argv[2:]
        if '--diagnostic' not in args:
            args = ['--diagnostic', *args]
        sys.argv = [sys.argv[0], *args]
        from agent.service_cli import main as service_cli
        service_cli()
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
