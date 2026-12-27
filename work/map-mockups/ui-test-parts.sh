S=${S:-$(mktemp -d)}; cd /home/pengejeen/jev-claude/agent-monitor
P=('^(korean|viewport)' '^(tabs|sessions|isolation|panel)' '^(regress|automation)' '^map' '^control')
i=0; for r in "${P[@]}"; do i=$((i+1)); [ $i = 5 ] && wait; mkdir -p $S/ui$i; SECTIONS="$r" PORT_BASE=$((8800+i*30)) OUT_DIR=$S/ui$i node tests/ui/smoke.mjs > $S/ui$i.txt 2>&1 & done; wait
grep -oP "await section\(\K('[^']+')" tests/ui/smoke.mjs | tr -d "'" | while read n; do c=0; for r in "${P[@]}"; do echo "$n" | grep -qE "$r" && c=$((c+1)); done; [ $c = 1 ] || echo "section covered $c times: $n"; done
for i in 1 2 3 4 5; do grep -E "^FAIL" $S/ui$i.txt | cut -c1-300; grep passed $S/ui$i.txt | cut -c1-60; done
