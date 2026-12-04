#!/usr/bin/env bash
# P6 local-model benchmark: per model, one llama-server on 127.0.0.1, then
#   P1 gated reader (held-out bank, main bank), PR #7 reader (held-out bank), live narration (talker, 15 turns).
set -u
S=${BENCH_DIR:?set BENCH_DIR to a folder holding models/, the llama-server build and bench/}
LS=$S/sdist/llama_cpp_python-0.3.36/vendor/llama.cpp/build/bin/llama-server
OUT=$S/bench/results; mkdir -p $OUT
URL=http://127.0.0.1:8081
MAIN=${REPO_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}
for m in "$@"; do
  echo "=== $m $(date -u +%H:%M:%S)"
  $LS -m $S/models/$m.gguf --host 127.0.0.1 --port 8081 -c 8192 -t 4 --parallel 1 --jinja > $OUT/$m.server.log 2>&1 &
  SP=$!
  for i in $(seq 120); do curl -sf $URL/health >/dev/null && break; sleep 2; done
  rss() { ps -o rss= -p $SP | awk '{printf "%.0f", $1/1024}'; }
  echo "rss_after_load_mb $(rss)" > $OUT/$m.mem
  (cd $S/wt-p1 && timeout 5400 python3 -m benchmarks.interp_model_eval --provider openai-compat --local-url $URL --local-model $m \
      --bank heldout --json $OUT/$m.p1_heldout.json > $OUT/$m.p1_heldout.txt 2>&1)
  echo "p1_heldout rc=$? $(date -u +%H:%M:%S)"
  (cd $S/wt-p1 && timeout 5400 python3 -m benchmarks.interp_model_eval --provider openai-compat --local-url $URL --local-model $m \
      --baseline --json $OUT/$m.p1_main.json > $OUT/$m.p1_main.txt 2>&1)
  echo "p1_main rc=$? $(date -u +%H:%M:%S)"
  (cd $S/wt-pr7 && timeout 5400 python3 $S/bench/pr7_heldout.py $URL/v1 $m $OUT/$m.pr7_heldout.json > $OUT/$m.pr7_heldout.txt 2>&1)
  echo "pr7_heldout rc=$? $(date -u +%H:%M:%S)"
  (cd $MAIN && timeout 7200 python3 $S/bench/narr_live.py $URL $m talker 15 b6 $OUT/$m.narr.json > $OUT/$m.narr.txt 2>&1)
  echo "narr rc=$? $(date -u +%H:%M:%S)"
  echo "rss_peak_mb $(rss)" >> $OUT/$m.mem
  kill $SP; wait $SP 2>/dev/null
done
echo DONE
