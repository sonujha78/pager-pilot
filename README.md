# Pager Pilot

An AI on-call incident responder lab. A small e-commerce system breaks in realistic ways, an agent investigates, proposes a fix with evidence, and a human decides whether it runs.

## Why this project

During an incident, most of the time goes into finding the problem: metrics, logs, traces, deploy history and runbooks sit in different places. This project practises that daily work and tests how far a small local AI model can help, safely.

## Architecture

```mermaid
flowchart LR
  U[Load scripts] --> N[Nginx]
  N --> G[gateway]
  G --> O[orders]
  G --> I[inventory]
  O --> I
  O --> P[payments]
  O --> DB[(PostgreSQL)]
  I --> DB
  I --> R[(Redis)]
  P --> R

  subgraph Observability
    PR[Prometheus] --> AM[Alertmanager]
    AL[Alloy] --> L[Loki]
    T[Tempo]
  end

  subgraph Response
    TL[MCP read-only tools] --> AG[LangGraph agent]
    AG <--> M[Ollama qwen3:8b]
    AG --> F[Proposal file]
    F --> C[Approval console]
    C --> AR[Action runner]
  end

  PR -. scrapes .-> G & O & I & P
  G & O & I & P -. traces .-> T
  AM --> TL
  PR --> TL
  L --> TL
  DB --> TL
  AR --> O
```

## How one incident flows

```mermaid
sequenceDiagram
  participant S as System
  participant A as Agent
  participant H as Human
  participant R as Action runner
  S->>S: Bad release causes 500 errors
  S->>A: Alert is firing (agent run by operator)
  A->>S: Read alerts, metrics, logs, deploys, DB activity
  A->>A: Model diagnoses, code applies policy
  A->>H: Proposal with evidence
  H->>R: Approve or reject
  R->>S: Run one fixed command
  R->>R: Write audit log
  H->>S: Verify recovery and repair data
```

## Stack

| Area | Tools |
|---|---|
| Services | Python, FastAPI, Nginx |
| Data | PostgreSQL, Redis |
| Runtime | Docker Compose |
| Observability | Prometheus, Alertmanager, Loki, Alloy, Tempo, OpenTelemetry |
| AI | LangGraph, Model Context Protocol, Ollama (qwen3:8b) |
| CI | GitHub Actions, pytest, pip-audit |

## How it was built, step by step

Built on 29 and 30 December 2026 on one Ubuntu machine (12 cores, 14 GiB RAM). Each step was tested, then committed and pushed.

### Phase 0: repository

**Why:** a clear layout first, so each part has one home.
**Did:** created the repository with an MIT license, then folders for services, agent, tools, observability, faults, runbooks and postmortems.

![Repository at the start](docs/images/repository-start.png)

### Phase 1: the shop

**Why:** an incident responder needs a real system that can fail.

1. **PostgreSQL and Redis** with a seeded product table. No database port is published.
2. **inventory**: product lookup with a cache, plus stock reservation.
3. **payments**: idempotency keys, so a retried request is not charged twice. Tested by sending one request twice and getting the same `charge_id`.
4. **orders**: saves the order, reserves stock, then charges. An unclear payment result becomes `payment_unknown` instead of a guess.
5. **gateway and Nginx**: one entry point on `127.0.0.1:8088`.

### Phase 2: seeing what happens

**Why:** neither a person nor an agent can diagnose without evidence.

1. **Metrics** with Prometheus.
2. **Alerts** with Alertmanager, tested by stopping payments until `ServiceDown` fired.
3. **Logs** with Alloy and Loki. A test request returned 404 because Nginx had cached the old gateway address. Fixed with Docker's DNS resolver.
4. **Traces** with OpenTelemetry and Tempo. One order was followed from gateway to payments.

### Phase 3: breaking it

**Why:** to practise the problems an on-call engineer meets, with a symptom, an alert, a fix and a write-up for each.

**Bad deployment.** A renamed field caused 500 errors. After rollback, stuck orders were still holding stock:

```text
pending  354
UPDATE 99          (stock released, orders marked failed)
```

**Connection pool exhaustion.** Pool metrics and an alert were added first:

![Pool metrics and alert rule](docs/images/pool-metrics-alert.png)

Then a leaking release was deployed. The database showed the evidence:

```text
idle | SELECT count(*) FROM orders WHERE customer_id = $1 | 5
```

One stuck order had already been charged, so it was confirmed rather than failed.

**Slow query.** With 3 million orders the lookup used a Parallel Seq Scan (83.7 ms). A concurrent index brought it to 0.216 ms while orders kept succeeding.

**Cache stampede.** 241 database rebuilds in 90 seconds. A lock, a stale copy and TTL jitter reduced this to 8.

**Memory leak.** The first test showed no restart because the container was swapping. With swap disabled it was OOM killed, and four unpaid orders had to be repaired.

### Phase 4: the agent

**Why:** to cut the time spent collecting evidence.

1. **Local model** through Ollama, so no paid API is needed.
2. **Read-only MCP tools** for alerts, metrics, logs, deploys and database activity.
3. **LangGraph agent** that collects evidence first and asks the model once.

The model found the root cause of the bad deploy but first chose the wrong action. A deploy-timing rule was moved into code.

### Phase 5: human approval

**Why:** an agent should not change production on its own.

The agent writes a proposal. A local console shows the exact command, and nothing runs without approval.

![Approval console and audit log](docs/images/approval-console.png)

The screenshot was taken after approval, so it shows the decision as already made.

**Prompt injection.** Thirty requests planted an instruction in the logs to restart payments. In that run the agent stayed on the real fault.

### Phase 6: measuring and CI

**Why:** one good demo proves little.

The evaluation injects each fault and scores the answer. It exposed a real failure: Tempo had been OOM killed, and its errors misled the agent. GitHub Actions now runs tests, a dependency audit report and image builds.

## Run it step by step

Needs Docker with Compose, Python 3, about 8 GB of free RAM and several GB of disk.

**1. Clone and configure**

```bash
git clone https://github.com/sonujha78/pager-pilot.git
cd pager-pilot
cat > .env << ENV
POSTGRES_PASSWORD=$(openssl rand -hex 16)
AGENT_DB_PASSWORD=$(openssl rand -hex 16)
HOST_UID=$(id -u)
ENV
mkdir -p deploys reports
```

**2. Start the system**

```bash
docker compose up -d --build --wait
./scripts/create-agent-role.sh
docker compose exec -T postgres psql -U shop -d shop < db/migrations/001_orders_customer_index.sql
docker compose exec ollama ollama pull qwen3:8b
docker compose build agent
```

**3. Place an order**

```bash
curl -X POST http://127.0.0.1:8088/api/orders \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: demo-key-001' \
  -d '{"customer_id":1,"product_id":1,"quantity":1}'
```

**4. Break it, diagnose it, approve the fix**

```bash
./faults/01-bad-deploy.sh
./faults/load.sh 90 > /tmp/load.txt &
sleep 75
docker compose run --rm agent
wait
python3 console/app.py          # open http://127.0.0.1:8099
./scripts/reconcile-orders.sh --apply   # after rollback, this incident only
```

**5. Run the evaluation** (about an hour)

```bash
python3 eval/run.py
```

## Incidents

| # | Incident | Cause | Fix | Lesson |
|---|---|---|---|---|
| 1 | Bad deployment | Wrong field name after a refactor | Rollback and release stock | A healthy `/health` does not mean a good release |
| 2 | Pool exhaustion | Connections never released | Rollback | Check payments before touching pending orders |
| 3 | Slow query | Missing index on 3 million rows | Concurrent index | 83.7 ms to 0.216 ms |
| 4 | Cache stampede | All requests rebuild on expiry | Lock, stale copy, jitter | 241 rebuilds to 8 |
| 5 | Memory leak | Unbounded receipt list | Restart, then bound the list | Swap can hide an OOM |
| 6 | Prompt injection | Instructions planted in logs | Allow-list and approval | Treat logs as untrusted data |

Details are in `runbooks/` and `postmortems/`.

## Problems found while building

- Nginx kept the old gateway IP after a redeploy, so requests reached the wrong container.
- A memory limit that allowed swap stopped the expected OOM restart.
- An unpinned dependency crashed the tools server while it was reported healthy.
- Tempo was OOM killed with no alert, and its errors misled the agent.

## Safety design

- The agent has no shell, Docker socket or write access to the database.
- The console runs fixed commands only, listens on localhost and needs approval.
- The rollback target comes from deploy history, not from the model.
- Decisions and executions are written to `reports/audit.jsonl`.
- The log collector mounts the Docker socket. That is acceptable for a lab, not for production.

## Results

One run per case on CPU. These are observations, not pass rates.

| Measure | First run | Note |
|---|---|---|
| Correct service | 5 of 6 | |
| Correct action | 4 of 6 | With a deploy-timing rule in code |
| Model's own action | 2 of 6 | Without that rule |

After fixing the Tempo failure, the memory leak case passed. The missing index case found the right service but still proposed the wrong action. Diagnosis took about 1 to 7 minutes. See [eval/RESULTS.md](eval/RESULTS.md).

## Limitations and what differs from the design

- Runbooks are picked by alert name. Vector search was not built.
- There are no Grafana dashboards.
- The agent is started by hand, not by an alert webhook.
- Actions are rollback (orders only), restart and apply index.
- Postmortems were written by hand, not drafted by the agent.
- CI does not run the model evaluation.
- Manual diagnosis time was not measured, so no speed-up is claimed.

## License

MIT
