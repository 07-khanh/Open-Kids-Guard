"""Compile with Python 3.13/pip-tools 7.5.2, preserving inactive direct pins.

pip-tools omits false markers. Carry fully pinned inactive requirements forward
(currently only dependency-free pywin32); Windows resolves these normally.
Declare platform-specific transitive dependencies explicitly in the inputs and
check Windows wheels before accepting cross-host generated locks.
"""
import os
from pathlib import Path
import subprocess
import sys

from packaging.requirements import Requirement


def main():
    if sys.version_info[:2] != (3, 13):
        raise SystemExit('Compile with Python 3.13')
    os.chdir(Path(__file__).resolve().parent.parent)
    for name in ('backend', 'windows-agent', 'dev', 'windows-build'):
        source = Path('requirements') / f'{name}.in'
        target = source.with_suffix('.txt')
        subprocess.run([sys.executable, '-m', 'piptools', 'compile',
                        '--resolver=backtracking', '--strip-extras', '--allow-unsafe',
                        '--no-emit-index-url', '--no-emit-trusted-host',
                        '--output-file', str(target), str(source)], check=True,
                       env={**os.environ, 'CUSTOM_COMPILE_COMMAND':
                            'python requirements/compile.py'})
        inactive = []
        for line in source.read_text().splitlines():
            if not line.strip() or line.startswith(('#', '-')):
                continue
            requirement = Requirement(line)
            if requirement.marker and not requirement.marker.evaluate():
                pins = list(requirement.specifier)
                if len(pins) != 1 or pins[0].operator != '==' or '*' in pins[0].version:
                    raise SystemExit(f'Inactive requirement must be pinned: {line}')
                inactive.append(str(requirement))
        if inactive:
            with target.open('a') as output:
                output.write('\n# Pinned inactive platform requirements from the input.\n')
                output.write('\n'.join(inactive) + '\n')


if __name__ == '__main__':
    main()
