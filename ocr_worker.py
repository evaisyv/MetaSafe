"""DECIMER entrypoint in an isolated process (safe for TensorFlow on macOS).

Print only one machine-readable line with a unique prefix. TensorFlow/DECIMER
may emit logs on stdout; the calling server ignores everything except this line.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

PREFIX = 'METASAFE_OCR_RESULT:'


def main(path: str) -> int:
    try:
        from ocsr import recognize
        result = recognize(Path(path).read_bytes())
        print(PREFIX + json.dumps({'ok': True, 'result': result}, ensure_ascii=False), flush=True)
        return 0
    except Exception as exc:
        print(PREFIX + json.dumps({'ok': False, 'error': f'{type(exc).__name__}: {str(exc)[:500]}'}, ensure_ascii=False), flush=True)
        return 1


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(PREFIX + json.dumps({'ok': False, 'error': 'Image non fournie'}))
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
