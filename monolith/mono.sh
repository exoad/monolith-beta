#!/bin/sh
# mono.sh PYTHON [ARGUMENT...]: starts the program and waits for it. However it ends, the terminal is then as before.
python=$1 main=${0%/*}
shift
for word; do
  case $word in run|pieces|undo|remove|restore|--selfcheck|--help|-h) exec "$python" "$main" "$@";; esac  # these need no screen
done
exec 3<&0 4>&2 2>/dev/null
cooked=$(stty -g) && file=$(mktemp) || exec "$python" "$main" "$@" 2>&4 3<&- 4>&-  # no terminal, nothing to give back
exec 5<>"$file"  # here the program leaves word which chat is saved
rm -f "$file"

MONOLITH_NOTE=5 "$python" "$main" "$@" <&3 2>&4 3<&- 4>&- &
child=$!
trap 'again=1; kill -TERM $child' TERM
trap 'again=1; kill -HUP $child' HUP
trap 'again=1; for i in 1 2 3 4 5; do kill -INT $child && sleep 0.1 || break; done' INT  # Python hears it only a moment after its start
while again=; wait $child; now=$?; [ $now = 127 ] || code=$now; [ "$again" ]; do :; done  # a signal ends wait too early

why=
[ "$(stty -g)" = "$cooked" ] || case $(stty -a) in *-icanon*)
  why="the code it ran"
  printf '\030\033\\\033[?2026l\033[<u\033[>4;0m\033[0 q\033]112\033\\\033[0m\033[?7h'  # as CUT and OFF in term.py
  printf '\033[?%sl' 2004 1004 1006 1003 1002 1000 1049
  printf '\033[?25h'
  stty min 0 time 2
  cat >/dev/null  # what the mouse has sent until now is not for the shell
  stty "$cooked";;
esac
case $code in
  132|133|134|135|136|138|139) why="a crash in the code it ran";;
  137) why="the system, for lack of memory, or by kill -9";;
esac
read -r saved <&5
[ "$why" ] && printf '%s\n' "Monolith was ended by $why.${saved:+ The chat is saved: mono --resume $saved}"
exit $code
