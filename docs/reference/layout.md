# Layout

Where each part of the repository lives.

| Path | What |
|---|---|
| `docker-compose.yml` | the arena: coordinator, ClickHouse, otelcol, dashboard |
| `bin/arena` | the local entry point, and the one that cannot leak |
| `coordinator/gentar/` | the engine — bench tiers, oracle runner, pty driver, assertions, spans, reports |
| `coordinator/scenarios/` | the suites |
| `bench-template/` | deterministic bench template builder; `VERSION` pins the agent CLI |
| `dashboard/generate.py` | stateless HTML renderer over the spans table |
| `bin/redact`, `bin/bench-reap` | publish-time redaction; stranded-sandbox cleanup |
| `bin/bench-host-provision` | builds an Ubuntu 24.04 bench host: isolated bench account, rootless Docker, pinned sbx, headless keyring |
| `bin/docker-identity` | the run's Docker daemon (socket), and local mode's coordinator uid: rootless 0:0, rootful the user, unknown refused |
| `bin/update-subject` | moves an adopter to another gentar ref; what `gentar/run.sh --update` runs |
| `migrations/` | the scenario format's number, and the migration to each new one |
| `kit/` | the programs a repository's `gentar/run.sh` hands over to: run, plan, dry-run, drift gate, release gate, mirror |
| `subject-template/` | what a repository copies: the starter, its pin, and templates for its own files |
| `subject-template/mirror/` | the kit for a PUBLIC repository: its workflow variant (`public/`) and the private arena mirror's files (`arena/`) |
| `docs/design.md` | the design of record, with every decision and why |
| `docs/subject-integration.md` | the adoption contract |
