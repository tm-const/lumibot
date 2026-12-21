# Local profiles and startup

Use the existing `.venv`, `requirements-quant.txt` and recorded lock/upstream SHA.
No provider credentials or external order access are required for demo mode.
Set the access credential in your own secret manager/environment, or point its
explicit file variant at your private runtime-mounted file. Do not commit it.

```sh
.venv/bin/python -m quant_lab.terminal --demo
```

The terminal binds loopback by default. A dedicated private state directory is
required; demo and observed research state cannot be mixed. Stop with Ctrl-C;
in-flight research is interrupted, not relabeled completed or resent as orders.

Docker Compose uses an explicit mounted administrator credential file:

```sh
export QUANT_TERMINAL_ADMIN_TOKEN_FILE='<your-private-runtime-secret-file>'
docker compose --env-file /dev/null -f terminal/compose.yaml config --quiet
docker compose --env-file /dev/null -f terminal/compose.yaml up --build research
```

`research` is the existing default **synthetic demo/core** service on loopback
8765, preserving its prior service name. Optional `research`/`ml` profiles select
the `advanced` observed-research service explicitly:

```sh
docker compose --env-file /dev/null -f terminal/compose.yaml --profile research up --build advanced
```

The advanced instance binds loopback 8767, uses a different state volume and
does not seed synthetic data or fetch providers. Upload only licensed local
history with explicit retention. `--profile ml` selects the same bounded
advanced instance; it does not create another worker or require a GPU. Target
one service explicitly to avoid starting an unnecessary demo alongside it.

Both roles reuse the same application/image, private network, one idle research
queue and persistent SQLite/DuckDB owner. Expensive jobs start only on authorized
requests. AI/paper profiles are deliberately unavailable until those services
are qualified; monitoring belongs to this application's operational workspace.
The default never starts broker or model-service calls.

Do not use `down -v` against operator state. Stop only the selected project/service
and retain volumes. Image/runtime, migration, backup and recovery acceptance must
be reviewed before treating a container candidate as privately deployable.
