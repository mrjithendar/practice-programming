# practice-programming

Programming practice for moks-cms sites (today [jithendar.com/python-practice](https://jithendar.com/python-practice)):
the sandboxed code executor, one sandbox image per language, the problem bank, and the executor's Kubernetes
manifests. The practice pages, the admin and the seeding are part of the CMS
([moks-cms](https://github.com/moks-tech/moks-cms), `services/www/src/lib/practice`). Moved here on 2026-11-16: the executor from
moks-cms `services/executor`, the problems from jithendar.com `content/python-practice`, history kept.

| Path | Contents |
|---|---|
| [`executor/`](executor/README.md) | FastAPI API + dispatcher (Redis queue, a fresh sandbox pod per job, gVisor optional), tests, `Dockerfile` |
| `executor/sandbox/` | The Python sandbox image and `runner.py`, which runs inside it |
| `executor/tools/build_problems.py` | Validates the problems (every reference solution runs through the real runner) and writes the catalog |
| `problems/python/` | `roles.yaml`, `topics.yaml`, `problems/*.yaml` (written by people) and `catalog.generated.json` (generated, committed) |
| `Dockerfile.catalog` | `practice-catalog`: the generated catalogs, one folder per language, copied into a site by an init container |
| `kubernetes/` | `practice-executor-*.yaml`: RuntimeClass (optional gVisor), RBAC, admission policies, quota, the API and dispatcher, NetworkPolicies (namespace `jithendar`) |
| `scripts/` | `manifests.sh`, rollout (`ci-rollout.py`, `keep-live-images.py`, `ci-app-manifests.py`), `install-gvisor-mk4.sh`, `verify-practice-sandbox.sh`, `create-practice-executor-secrets.sh` |
| [`docs/`](docs/PYTHON_PRACTICE_EXECUTOR.md) | Threat model, architecture, turning it on, operating it |

## CI (`.github/workflows/ci.yml`)

- **Pull requests:** executor tests, catalog validity and freshness, the manifests render, the scripts' tests.
- **Push to `master`:** the same checks, then images (`practice-executor:<commit>`, `practice-sandbox:<commit>`, both
  also `:latest`; `practice-catalog:latest`).
- **Deploy** (when `PRACTICE_EXECUTOR_DEPLOY=true`): apply the application objects, roll the executor onto
  `<commit>`, and restart the sites that load the catalog if it changed.

## Writing a problem

Add `problems/python/problems/<level>.yaml` entries, then:

```sh
pip install pyyaml
python executor/tools/build_problems.py      # validates and rewrites problems/python/catalog.generated.json
```

Commit both. After the merge, the sites pick up new and changed problems on their next start (CI restarts them).

## Another language

The executor's runtimes are a map, runtime id → sandbox image (`EXECUTOR_RUNTIMES` in
`kubernetes/practice-executor-40-executor.yaml`; today only `python-3.13`). A new language needs a sandbox image with
its own runner (same result protocol: `docs/PYTHON_PRACTICE_EXECUTOR.md`), a problem folder `problems/<language>/` with
a builder that writes its catalog, the image built in CI, and support in moks-cms's practice pages, which today
assume Python.

## Setup (once)

The deploy job reaches the Contabo k3s cluster through an SSH tunnel (`.github/actions/contabo-k3s-api`; its API only
answers the administrators' addresses). Its secrets, `CONTABO_K3S_SSH_KEY`, `CONTABO_K3S_SSH_HOST`,
`CONTABO_K3S_CA_DATA`, `CONTABO_K3S_CI_APPLY_TOKEN` and `CONTABO_K3S_CI_TOKEN`, are written here by
mrjithendar/k8s-deployments → Actions → Contabo k3s CI access (`contabo-k3s/ci-access.yml` there). It uses the
ServiceAccounts `github-ci-applier` and `github-ci-deployer` from jithendar.com's manifests. Variable
`PRACTICE_EXECUTOR_DEPLOY=true` turns the deploy on. `scripts/setup-ci-deployer.sh` and `scripts/setup-ci-applier.sh`
are mk4's (`MK4_*`). First-time cluster steps: `setup-practice-runner.sh`.

## License

Copyright (c) 2026 Jithendar Dharmapuri. All rights reserved.
