"""OGK-Agent source entry point; imports never start discovery or enforcement."""
if __name__ == '__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from agent.service_cli import main
    main()
