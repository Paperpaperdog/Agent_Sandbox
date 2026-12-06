# SWE-perf django-11099 step inventory

- Trace: `/home/bjin/Agent_Sandbox/benchmark/workloads/sweperf/trace.regenerated-from-traj.json`
- Entries: **15** (expected 15)

| step | cycle | command/reference | sleep | candidate assertion | notes |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | `ls -R \| grep ":$" \| head -n 20 && ls -F` | None | TBD after reference run (T4); do not invent | |
| 2 | 1 | `cat <<'EOF' > edit_file.py\n#!/usr/bin/env python3\nimport sys\nimport os\n\ndef replace_line(filepath, line_num, new...` | None | TBD after reference run (T4); do not invent | |
| 3 | 1 | `find django -name validators.py \| grep "contrib/auth"` | None | TBD after reference run (T4); do not invent | |
| 4 | 1 | `cat django/contrib/auth/validators.py` | None | TBD after reference run (T4); do not invent | |
| 5 | 2 | `cat <<'EOF' > reproduce_issue.py\nimport re\nfrom django.contrib.auth.validators import ASCIIUsernameValidator, Unico...` | None | TBD after reference run (T4); do not invent | |
| 6 | 2 | `python reproduce_issue.py` | None | TBD after reference run (T4); do not invent | |
| 7 | 2 | `python edit_file.py django/contrib/auth/validators.py replace "regex = r'^[\w.@+-]+$'" "regex = r'\A[\w.@+-]+\Z'"` | None | TBD after reference run (T4); do not invent | |
| 8 | 2 | `python reproduce_issue.py` | None | TBD after reference run (T4); do not invent | |
| 9 | 3 | `cat <<'EOF' > reproduce_issue.py\nimport re\nimport os\nfrom django.conf import settings\n\nif not settings.configure...` | None | TBD after reference run (T4); do not invent | |
| 10 | 3 | `python reproduce_issue.py` | None | TBD after reference run (T4); do not invent | |
| 11 | 3 | `cat <<'EOF' > reproduce_issue.py\nimport re\nimport os\nfrom django.conf import settings\n\nif not settings.configure...` | None | TBD after reference run (T4); do not invent | |
| 12 | 3 | `python reproduce_issue.py` | None | TBD after reference run (T4); do not invent | |
| 13 | 4 | `cat django/contrib/auth/validators.py` | None | TBD after reference run (T4); do not invent | |
| 14 | 4 | `rm reproduce_issue.py edit_file.py` | None | TBD after reference run (T4); do not invent | |
| 15 | 4 | `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && git add -A && git diff --cached` | None | TBD after reference run (T4); do not invent | |
