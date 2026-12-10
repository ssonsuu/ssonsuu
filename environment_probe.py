"""Run with the selected interpreter; avoid PowerShell -c quoting issues."""
import json
import sys
import sysconfig
from pathlib import Path

if __name__ == '__main__':
    print(json.dumps({'executable': sys.executable,
                      'base_executable': sys._base_executable,
                      'scripts': sysconfig.get_path('scripts'),
                      'user_scripts': sysconfig.get_path('scripts', scheme=sysconfig.get_preferred_scheme('user')),
                      'version': list(sys.version_info[:3]),
                      'is_venv': sys.prefix != sys.base_prefix}, ensure_ascii=True))
