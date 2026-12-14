#!/usr/bin/env bash
# Run in the extracted project folder using a fresh destination. Linux x86-64.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
: "${BIN_DIR:?Set BIN_DIR to the directory containing your TiDB 8.5.8 binaries}"
PY=${PY:-python3}
dest=${1:-rerun}
mkdir -- "$dest"
dest=$(realpath "$dest")
"$PY" -c 'import pymysql;print("PyMySQL",pymysql.VERSION)'
export RT
RT=$(mktemp -d /tmp/rasi-reproduce.XXXXXXXX)
export RASI_PORT=15413 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
unset RASI_USER RASI_PASSWORD
mkdir -m 700 "$RT/tools"
echo "Runtime files will remain at $RT for inspection"
for b in pd-server tidb-server tikv-server; do
    test -x "$BIN_DIR/$b"
    cp -- "$BIN_DIR/$b" "$RT/tools/$b"
done
stop_lab() {
    "$PY" -B lab.py stop
}
trap stop_lab EXIT
"$PY" -B lab.py start
cp -- "$RT/lab.json" "$dest/cluster.json"
"$PY" -B -u tidb_validate.py "$dest/study" --full
"$PY" -B -u rotating.py "$dest/study/matrix" "$dest/rotating"
"$PY" -B -u tidb_report.py "$dest/study" "$dest/rotating" "$dest/recomputed" | tee "$dest/summary.txt"
