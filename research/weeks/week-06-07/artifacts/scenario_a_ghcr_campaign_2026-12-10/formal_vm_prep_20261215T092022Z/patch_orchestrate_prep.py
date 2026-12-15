from pathlib import Path
import sys
evid = Path(sys.argv[1])
p = evid / "orchestrate_formal_vm_prep.sh"
text = p.read_text()
text = text.replace(
    "# Unbroken eight-cell VM-stratum validation on frozen tip 55a10e0 / OAR campaign.\n"
    "# Platforms: NP + Substrate + AS + Batch. No Fast / no APPROVE_REPEATS / no repeats.\n",
    "# Formal VM campaign PREP ONLY (deploy/preflight/smoke/auth-audit).\n"
    "# Execution tip 44228aa; tools tip e22140b. No formal matrix. APPROVE_REPEATS=0.\n",
)
old_sha = "GIT_SHA=55a10e0cddec365694a1b29a03ebe07370225184\n"
new_sha = (
    "GIT_SHA=44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8\n"
    "TOOLS_SHA=e22140beaa987659357d366cf52e1dd51df4adfe\n"
    "EXEC_REPO=${EXEC_REPO:-$(cat /tmp/scenario_a_exec_repo.txt)}\n"
    "TOOLS_REPO=${TOOLS_REPO:-$(cat /tmp/scenario_a_tools_repo.txt)}\n"
)
if old_sha not in text:
    raise SystemExit("GIT_SHA line missing")
text = text.replace(old_sha, new_sha, 1)
old_head = (
    'local_sha=$(git -C /home/bjin/Agent_Sandbox rev-parse HEAD)\n'
    '[[ "$local_sha" == "$GIT_SHA" ]] || fail "local HEAD $local_sha != freeze $GIT_SHA"\n'
)
new_head = (
    'tools_sha=$(git -C "$TOOLS_REPO" rev-parse HEAD)\n'
    '[[ "$tools_sha" == "$TOOLS_SHA" ]] || fail "tools HEAD $tools_sha != $TOOLS_SHA"\n'
    'exec_sha=$(git -C "$EXEC_REPO" rev-parse HEAD)\n'
    '[[ "$exec_sha" == "$GIT_SHA" ]] || fail "execution HEAD $exec_sha != $GIT_SHA"\n'
)
if old_head not in text:
    raise SystemExit("local HEAD check missing")
text = text.replace(old_head, new_head, 1)
start = text.find("# --- Rsync frozen tip ---")
end = text.find("# --- CP Python 3.14 + lock")
if start < 0 or end < 0:
    raise SystemExit(f"rsync markers missing {start} {end}")
rsync_new = r'''# --- Rsync execution tip + authorization tools ---
say "phase=rsync_tip"
rsync -az --delete \
  --exclude 'artifacts/' \
  --exclude 'results/' \
  --exclude 'research/weeks/week-06-07/artifacts/' \
  --exclude 'deploy/cluster-enoslib/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib-day/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib/archive_*/' \
  --exclude 'deploy/cluster-enoslib-day/archive_*/' \
  --exclude '.venv-py314/' \
  --exclude '.venv/' \
  -e "$RSYNC_SSH" \
  "$EXEC_REPO/" "root@$CP:/root/Agent_Sandbox/" \
  2>&1 | tee "$EVID/rsync_agent_sandbox.log" | tail -30
"${SSH[@]}" "root@$CP" "git config --global --add safe.directory /root/Agent_Sandbox; TREE=\$(git -C /root/Agent_Sandbox rev-parse HEAD); echo TREE=\$TREE; test \"\$TREE\" = \"$GIT_SHA\"" \
  || fail "execution GIT_SHA mismatch after rsync"
rsync -az --delete \
  --exclude 'results/' \
  --exclude 'deploy/cluster-enoslib/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib-day/.ephemeral_ssh/' \
  --exclude 'deploy/cluster-enoslib/archive_*/' \
  --exclude 'deploy/cluster-enoslib-day/archive_*/' \
  --exclude '.venv-py314/' \
  --exclude '.venv/' \
  -e "$RSYNC_SSH" \
  "$TOOLS_REPO/" "root@$CP:/root/Agent_Sandbox_tools/" \
  2>&1 | tee "$EVID/rsync_tools.log" | tail -20
"${SSH[@]}" "root@$CP" "git config --global --add safe.directory /root/Agent_Sandbox_tools; TREE=\$(git -C /root/Agent_Sandbox_tools rev-parse HEAD); echo TOOLS_TREE=\$TREE; test \"\$TREE\" = \"$TOOLS_SHA\"" \
  || fail "tools SHA mismatch after rsync"
say "phase=rsync_ok"

'''
text = text[:start] + rsync_new + text[end:]
text = text.replace(
    "uv python install 3.14\nuv venv --python 3.14 /root/.venv-py314",
    "uv python install 3.14.11\nuv venv --python 3.14.11 /root/.venv-py314",
)
text = text.replace(
    "assert sys.version_info[:2]==(3,14); print(\"opensandbox\", opensandbox.__version__)",
    "assert sys.version_info[:3]==(3,14,11), sys.version; print('python', sys.version); print('opensandbox', opensandbox.__version__)",
)
# Insert exact pin verification after opensandbox print line in remote block
needle = "print('opensandbox', opensandbox.__version__)'\n"
# The line is inside a single-quoted remote heredoc originally as:
# /root/.venv-py314/bin/python -c 'import sys,opensandbox; assert ...'
# After replace it may be broken because of quotes. Check.
if "assert sys.version_info[:3]==(3,14,11)" not in text:
    raise SystemExit("python version assert not patched")
# Also add pip freeze verify after uv pip install
text = text.replace(
    "uv pip install --python /root/.venv-py314/bin/python -r benchmark/requirements.txt\n",
    "uv pip install --python /root/.venv-py314/bin/python -r benchmark/requirements.txt\n"
    "/root/.venv-py314/bin/python - <<'DEPS'\n"
    "import importlib.metadata as md, sys\n"
    "from pathlib import Path\n"
    "want={}\n"
    "for line in Path('benchmark/requirements.txt').read_text().splitlines():\n"
    "    line=line.strip()\n"
    "    if not line or line.startswith('#') or '==' not in line: continue\n"
    "    n,v=line.split('==',1); want[n.strip()]=v.strip()\n"
    "bad=[]\n"
    "for n,v in want.items():\n"
    "    try: have=md.version(n)\n"
    "    except md.PackageNotFoundError:\n"
    "        bad.append(f'missing:{n}'); continue\n"
    "    if have!=v: bad.append(f'{n}:have={have}:want={v}')\n"
    "print('python', sys.version)\n"
    "assert sys.version_info[:3]==(3,14,11), sys.version\n"
    "assert not bad, bad\n"
    "print('DEP_LOCK_OK', len(want))\n"
    "DEPS\n",
)
cut_markers = [
    "# Walltime check before matrix",
    'say "phase=eight_cell_matrix"',
]
cut = None
for m in cut_markers:
    i = text.find(m)
    if i >= 0:
        cut = i
        break
if cut is None:
    raise SystemExit("matrix cut marker missing")
tail = Path(__file__).with_name("orchestrate_prep_tail.sh").read_text()
p.write_text(text[:cut] + "\n" + tail)
print("patched", p, "bytes", p.stat().st_size)
