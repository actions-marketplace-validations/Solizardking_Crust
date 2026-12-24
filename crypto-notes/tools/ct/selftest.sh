#!/bin/bash
# selftest.sh [CPUS]: the judge on simulated times; the timing test on the controls, plants.c and example/, where exactly the
# operations named leak_ have to differ; then the self-tests of the other tools.  About fifteen minutes on four quiet cores.
cd "$(dirname "$0")"; out=$(mktemp -d) || exit 1; trap 'rm -rf "$out"' EXIT; bad=0
say() { if [ $1 = 0 ]; then echo "ok   $2"; else echo "FAIL $2"; bad=1; fi; }
python3 simulate.py; say $? "judge, fine counter"
python3 simulate.py coarse; say $? "judge, coarse counter"
make -s OUT=$out && bash example/build.sh $out && bash link.sh $out plants plants.c -ldl || exit 1
echo 'plant - accepted X:0' > $out/accept
python3 run.py $out/run $out/@/{plants,c,rust}.so --build $out --inputs example/classes.py --accept $out/accept ${1:+--cpus $1} \
    --planted --calls 3000 --seconds 3 --finer 2 | cut -c1-150 | tee $out/log
[ "$(tail -n 1 $out/log)" = PASS ] && [ $(wc -l < $out/log) -gt 25 ]; say $? "planted leaks"
last=PASS other='steptaint x86step cmov'; [ "$(uname -m)" != x86_64 ] || other=armtaint  # the tools for the other architecture
for d in valgrind steptaint x86step armtaint scan float cmov landing; do r=$(bash $d/selftest.sh | tail -n 1); case $r in SKIP*) echo "skip $d${r#SKIP}"; [[ " $other " = *" $d "* ]] || last=INCOMPLETE ;; *) [ "$r" = PASS ]; say $? $d ;; esac; done
[ $bad = 0 ] || last=FAIL; echo $last; [ $last = PASS ]
