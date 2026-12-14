#!/usr/bin/env bash
# Use a new output directory. No connections to pre-existing database clusters.
set -euo pipefail
umask 077
if [[ $# != 1 || -z "$1" ]]; then
    echo 'Usage: bash reproduce.sh /path/to/new-run' >&2
    exit 2
fi
out="$(realpath -m -- "$1")"
cd -- "$(dirname -- "$0")"
if [[ -e "$out" || -L "$out" || "$EUID" -eq 0 ]]; then
    echo 'Run as a non-root user and choose an unused output path.' >&2
    exit 2
fi
py="${PYTHON:-python3.12}"
workers="${WORKERS:-3}"
export PGBIN="${PGBIN:-$PWD/deps/pgserver/pginstall/bin}"
export PYTHONPATH="$PWD/deps${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONUTF8=1
unset PYTHONOPTIMIZE
command -v taskset >/dev/null
command -v "${CC:-gcc}" >/dev/null
"$PGBIN/postgres" --version
test -f "$("$PGBIN/pg_config" --includedir-server)/postgres.h"
pair="$("$py" -B -c '
import os,sys,psycopg2
assert sys.version_info[:2]==(3,12) and __debug__
n=int(sys.argv[1])
cpus=sorted(os.sched_getaffinity(0))
assert 1<=n<=3 and len(cpus)>=2*n, "Need two CPUs per worker"
print(",".join(map(str,cpus[6:8] if len(cpus)>=8 else cpus[:2])))
' "$workers")"
mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
taskset -c "$pair" "$py" -B experiment.py smoke "$out/smoke"
"$py" -B run_study.py "$out/study" "$workers"
taskset -c "$pair" "$py" -B visibility.py "$out/visibility"
taskset -c "$pair" "$py" -B test_policy.py "$out/visibility" "$out/holdback"
taskset -c "$pair" "$py" -B boundary.py "$out/visibility" "$out/boundary"
"$py" -B audit.py "$out" "$out/analysis"
"$py" -B maintenance.py "$out" "$out/analysis"
"$py" -B summary.py "$out/analysis"
