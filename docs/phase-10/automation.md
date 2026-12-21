# Offline automation and qualification

`.github/workflows/quant-platform.yml` is scoped to this branch and custom paths.
It prepares Linux ARM64 Python 3.12.16, Node 22.19.0, exact runtime versions and
read-only repository permissions. Checkout/setup actions are pinned to full
upstream commit SHAs verified from their official repositories. Credentials are
not persisted by checkout. Pull requests use `pull_request`, not privileged
`pull_request_target`; there are no provider/broker/model secrets, publication or
deployment steps. Pending runs for the same ref cancel older runs.

The offline job checks dependency consistency, Ruff/format, the complete custom
Python suite (including migrations/recovery), frontend TypeScript/build/tests,
matched Playwright browser workflows and a disposable native container including
restart/crash/restore controls. Dependency/browser downloads are ordinary public
build inputs; application tests mock/block provider access. The workflow reuses
pip/npm caches but never caches private app state or credentials. Python static
type qualification beyond annotations/typed runtime contracts is not yet added;
frontend TypeScript is checked. The custom suite does not claim the entire remote
LumiBot integration catalog passed.

An independent advisory job uses isolated pip-audit and npm lockfile audit.
It fails on unresolved findings/service errors; no `continue-on-error`, ignored
filelock advisory or major-version metadata override hides the current blocker.
Container OS vulnerability scanning still needs qualification: installed Docker
Scout could not run without operator login. This workflow does not claim an OS
scan merely because it builds a container or checks package consistency.

Workflow jobs currently require a public repository, where standard runners are
available without paid private-runner billing. Enabling private execution needs
an explicit owner review of runner billing/access and removal of that guard.
[GitHub's runner inventory](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
identifies the `ubuntu-24.04-arm` label. No paid infrastructure was provisioned.

YAML, job boundaries and full-length action pins were checked locally. Local
steps have application/container evidence in the implementation report; this is
not a hosted green-CI receipt. The workflow has not been pushed or dispatched.
Remote publication requires separate authorization under the repository rules.
Configure branch protection to require offline and advisory jobs only after
reviewing a real hosted run; unresolved advisories must remain blocking.

Reproduce the local operational qualification using the existing environment:

```sh
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot .venv/bin/python scripts/qualify_quant_operations.py --seconds 60
PYTHON_DOTENV_DISABLED=1 LUMIBOT_DISABLE_DOTENV=1 LUMIBOT_CACHE_FOLDER=.cache/lumibot .venv/bin/python scripts/benchmark_quant_research.py
.venv/bin/python scripts/qualify_quant_container.py --docker <docker-cli>
node terminal/scripts/run-e2e.mjs
```

Only the container script contacts loopback Docker/HTTP endpoints. It creates
randomly named containers/volumes/networks and cleans only those resources.
It rejects remote Docker hosts, never prunes shared caches and never inspects or
stops operator workloads. The operational script uses in-process HTTP, disposable
synthetic state, blocked external sockets and an explicit maximum one-hour run.
Longer acceptance soaks are pending and need a separately planned run.
