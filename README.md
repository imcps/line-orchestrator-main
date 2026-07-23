# Line Orchestrator & Digital Twin

Command-and-control platform for automotive production-line autonomous
vehicle movement. Sits between MES and an infrastructure-based AVM
(Autonomous Vehicle Movement) system. See [CLAUDE.md](CLAUDE.md) for the
full architecture spec and design rules.

## Layout

```
app/
  api/           # FastAPI routes (thin) + DI wiring
  core/          # settings
  db/            # SQLAlchemy engine, session, ORM models (data layer)
  domain/        # enums, production flow, domain exceptions
  integrations/  # AVM/MES/mock-AWS boundaries (Protocol + mock)
  repositories/  # repository pattern over the data layer
  schemas/       # Pydantic v2 API contracts
  services/      # ALL business logic lives here
  simulation/    # SimPy-driven Digital Twin movement simulation
tests/           # pytest: service unit tests + API tests
```

## Run

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # runtime + test/lint tools
.venv/bin/alembic upgrade head                  # schema is owned by Alembic
.venv/bin/uvicorn app.main:app --reload
# Swagger UI: http://127.0.0.1:8000/docs
```

Defaults to SQLite (`orchestrator.db`). For PostgreSQL:
`export ORCH_DATABASE_URL=postgresql+psycopg2://user:pass@host/orchestrator`

## UI (Streamlit prototype)

```bash
.venv/bin/pip install -r requirements-ui.txt
.venv/bin/streamlit run ui/dashboard.py
# opens http://localhost:8501 (API must be running on :8000)
```

The dashboard is a read/act layer only — it calls the API for everything,
so state machines and twin-consistency guards apply identically from the
UI. Shows WIP metrics, vehicles, missions, stations, and the twin event
log; sidebar forms register stations/vehicles and report process
completion. Set `ORCH_API_URL` if the API runs elsewhere.

## Test & lint

```bash
.venv/bin/python -m pytest --cov=app --cov-fail-under=85
.venv/bin/ruff check app tests && .venv/bin/ruff format --check app tests
.venv/bin/mypy app
```

CI (GitHub Actions) runs the same gate on every push: lint, format,
mypy, tests with a coverage floor, and a clean `alembic upgrade head`.

## Transaction model (unit of work)

One transaction per request: `get_db` commits on success and rolls back on
any exception. **Repositories and services never commit** — they only
`flush()` (per SQLAlchemy session guidance: transaction scope is external
to data access). This makes multi-step operations like mission creation
(insert mission + update vehicle twin) atomic. Unique-constraint races are
caught at flush and mapped to `DuplicateError` (HTTP 409).

## Twin integrity

- **State machines** (`app/domain/state_machine.py`): every status change is
  validated against an explicit transition table; illegal transitions raise
  `InvalidTransitionError` (HTTP 422). An illegal transition in a digital
  twin is data corruption, so it fails loudly.
- **Event log** (`twin_events`, `GET /events`): append-only audit trail of
  every twin state change, written in the same unit of work as the change
  itself. Debugging trail today; KPI source and EventBridge outbox later.
- **Optimistic locking**: vehicles carry a `version` column
  (`version_id_col`); a stale concurrent update raises and maps to HTTP 409
  instead of silently overwriting twin state.

## Integration boundaries

- `app/integrations/avm.py` — `AvmClient` protocol + `SimulatedAvmClient`
  (M5: hands missions to the async movement simulation instead of
  completing them instantly; a real vendor client is a drop-in swap without
  touching services). `MockAvmClient` (instant-accept) remains for
  synchronous unit tests.
- `app/integrations/mes.py` — `MesClient` protocol + mock routing along the
  static flow (real MES adapter lands at M6).
- `app/integrations/messaging.py` — Mock AWS seam: `EventPublisher`
  (mock EventBridge; `TwinEventService` mirrors every twin event through it)
  and `CommandQueue` (mock SQS; `SimulatedAvmClient` enqueues movement
  commands, `MovementSimulator` consumes them). Both are Protocols — a real
  boto3 client is a drop-in swap later, same call sites.

## Bay Allocation Engine (M3) & Queue Engine (M4)

`AllocationService` (`app/services/allocation_service.py`) reserves a bay at
the destination station when `/process-complete` routes a vehicle onward;
if all bays are busy it falls back to the station's queue; if both are full
it raises 422 (congestion) and leaves the vehicle exactly where it is.
Reservation happens at mission-creation time (not on arrival), using
`SELECT ... FOR UPDATE SKIP LOCKED` for bay selection and a plain blocking
`SELECT ... FOR UPDATE` for the queue's capacity counter — both are no-ops
on SQLite (dev/tests) and real row locks on PostgreSQL (prod). When a bay
frees up (`AllocationService.release_and_drain`), the station's
longest-waiting queued vehicle (tracked via `Vehicle.queued_at`) is
automatically redispatched into it.

Stations with no bays/queues registered at all are legacy passthrough —
missions route straight to the station name, exactly like before these
milestones existed.

## Digital Twin movement simulation (M5)

`MovementSimulator` (`app/simulation/movement_simulator.py`) runs on its own
background thread with a SimPy `RealtimeEnvironment`, consuming movement
commands off the mock-SQS queue and driving each vehicle from its source to
its destination station over real (scaled) time — updating
x/y/speed/heading along the way so `GET /vehicles` shows genuine motion,
then finalizing arrival (`MovementService.arrive`), which occupies the
twin (station/bay/queue) it landed at. Controlled via:

| Variable | Default | Notes |
|---|---|---|
| `ORCH_SIM_ENABLED` | `true` | Disabled automatically in tests (`create_app(enable_simulator=False)`) |
| `ORCH_SIM_SPEED_FACTOR` | `1.0` | Real-time divisor; `10.0` = 10x faster demo playback |

## Mocked MES event stream

`MesStreamSimulator` (`app/simulation/mes_stream_simulator.py`) runs on its
own background thread, ticking at a fixed real-time interval so the twin
stays alive without manual API calls — each tick either spawns a new
vehicle at the first station in the production flow, or reports a random
in-flight vehicle's process completion (exactly what a real MES would push
over an event stream). Every completion goes through the same
`OrchestrationService.process_complete` path a real HTTP call would, so it
exercises bay allocation, queue fallback, and the movement simulation
exactly like manual testing did — this is what keeps vehicles moving
without you doing anything. Expected business failures (twin conflicts,
congestion) are caught and logged per-tick, not fatal to the loop.
Controlled via:

| Variable | Default | Notes |
|---|---|---|
| `ORCH_MES_STREAM_ENABLED` | `true` | Disabled automatically in tests (`create_app(enable_mes_stream=False)`) |
| `ORCH_MES_STREAM_INTERVAL_SECONDS` | `5.0` | Real seconds between ticks |

## Milestone status

- [x] M1 — Basic API: /vehicles, /stations, /missions (+ /health)
- [x] M2 — POST /process-complete: twin-consistency guard, MES-driven
      routing, auto mission creation, end-of-flow completion
- [x] M3 — Bay allocation engine (`SELECT … FOR UPDATE` on bays)
- [x] M4 — Queue engine (capacity + FIFO drain on bay release)
- [x] M5 — Simulated AVM: SimPy-driven async movement (real vendor client
      is a drop-in swap behind the same `AvmClient` protocol)
- [ ] M6 — MES integration (protocol in place, swap the mock)

## Notes / deliberate decisions
- Domain entities are currently the ORM models. If simulation (SimPy) needs
  DB-free entities, introduce pure dataclass entities + mappers at M4/M5 —
  deferred until there are two consumers, per YAGNI.
- Mission creation already updates the vehicle twin (destination, mission
  link, READY) so the twin can always answer "where is every vehicle going".
- Status columns use `sa.Enum(native_enum=False)`: VARCHAR + CHECK constraint,
  portable across SQLite/PostgreSQL without `CREATE TYPE` migration pain.
- Timestamps are timezone-aware UTC (`DateTime(timezone=True)`).
