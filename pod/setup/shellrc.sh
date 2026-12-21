# shellcheck shell=bash
# Sourced by every interactive shell (hook installed into ~/.bashrc by bootstrap.sh).
# Deliberately tiny: both authors share the root account, so nothing author-specific is set here.
for _rtar_d in "$HOME/.local/bin" /workspace/setup/bin; do
  case ":$PATH:" in *":$_rtar_d:"*) ;; *) export PATH="$_rtar_d:$PATH" ;; esac
done
unset _rtar_d
alias rtar-help='cat /workspace/README.md'
