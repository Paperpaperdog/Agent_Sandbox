# OpenSandbox Batch reference FAIL — MISSING_API_KEY (20261214T150902Z)

During the eight-cell matrix, `opensandbox_batch` reference failed at acquire:

> Authentication credentials are missing. Provide API key via OPEN-SANDBOX-API-KEY header. [MISSING_API_KEY]

Root cause: `benchmark/configs/runtime.env` on the CP had `OPEN_SANDBOX_API_KEY=` **empty**
after a GIT_SHA scrub of the env file. Keyfile `/root/opensandbox-api-key.txt` was intact
(len 63). Matrix sourced the empty env var and overwrote any ambient key.

Mitigation: restore API key from keyfile into `runtime.env`, verified Batch create/destroy
smoke, then authorized Batch-only retry (reference+idle) with unique stamp.
