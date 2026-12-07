FROM swebench/sweb.eval.x86_64.django_1776_django-11099:latest
LABEL "sweperf.base_image"="swebench/sweb.eval.x86_64.django_1776_django-11099:latest"
LABEL "sweperf.trajectory_source"="/home/bjin/sweperf-rebuild/django-11099/trajs/django__django-11099.traj.json"
ENV SWEPERF_BASE_IMAGE="swebench/sweb.eval.x86_64.django_1776_django-11099:latest"
ENV SWEPERF_TRAJECTORY_SOURCE="/home/bjin/sweperf-rebuild/django-11099/trajs/django__django-11099.traj.json"
RUN echo '{"base_image": "swebench/sweb.eval.x86_64.django_1776_django-11099:latest", "trajectory_source": "/home/bjin/sweperf-rebuild/django-11099/trajs/django__django-11099.traj.json"}' > /sweperf_metadata.json
# Ensure python3 and pexpect are installed (sometimes SWE-bench images have python but no pexpect)
RUN if command -v pip &> /dev/null; then pip install pexpect; else apt-get update && apt-get install -y python3-pexpect; fi
COPY generate-images/replay.py /replay.py
COPY django__django-11099_trace.json /trace.json
ENTRYPOINT ["python3", "/replay.py", "/trace.json"]
