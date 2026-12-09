"""Wait for parent containment before starting any ETL executable."""
import subprocess
import sys

if __name__ == '__main__':
    if sys.stdin.readline() != 'GO\n' or len(sys.argv) < 2:
        raise SystemExit(2)
    raise SystemExit(subprocess.call(sys.argv[1:], stdin=subprocess.DEVNULL))
