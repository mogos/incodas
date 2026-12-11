# Exemplar Patterns: BAD Versus GOOD Supervision

## Pattern 1: trap_exit swallowing every exit versus monitor the dependency

- BAD: a leaf worker traps exits to survive its clients and then ignores what it trapped:

```elixir
def init(_arg) do
  Process.flag(:trap_exit, true)
  {:ok, %{}}
end

def handle_info({:EXIT, _pid, _reason}, state), do: {:noreply, state}
```

Why it fails: the worker now survives crashes it should not survive, unread exit messages accumulate in the mailbox forever, and a genuinely dead dependency looks like a quiet, healthy process. The swallow-all clause also hides graceful `:shutdown` exits that the supervisor needs to see.

- GOOD: do not link unless fate is shared; monitor and handle each exit class deliberately:

```elixir
require Logger
ref = Process.monitor(dependency_pid)
def handle_info({:DOWN, ^ref, :process, _pid, reason}, state) do
  Logger.warning("dependency down: #{inspect(reason)}")
  {:stop, {:dependency_down, reason}, state}
end
```

Walkthrough: the worker dies loudly when its one real dependency dies, the supervisor restarts it into a state where the dependency is re-resolved, and the `DOWN` clause is the only exit a reviewer must reason about. Trap exits only in supervisors and in processes that translate child exits on purpose, with one clause per exit class.

## Pattern 2: overbroad one_for_all versus rest_for_one pipeline

- BAD: four independent stages (ingest, normalize, enrich, notify) under `one_for_all` because "they work together". One malformed record crashing `normalize` restarts ingest (dropping its connections), enrich, and notify on every bad message, replaying the same poison record at full rate: a manufactured restart storm.
- GOOD: order the pipeline by dependency and use `rest_for_one`, so a crash restarts the failed stage and everything downstream that depended on it, while upstream stages keep running:

```elixir
children = [
  MyApp.Ingest,
  MyApp.Normalize,
  MyApp.Enrich,
  MyApp.Notify
]
Supervisor.init(children, strategy: :rest_for_one, max_restarts: 5, max_seconds: 10)
```

Walkthrough: ingest owns upstream connections and survives a normalize crash; normalize, enrich, and notify restart together because their derived state is only mutually consistent. If the stages were truly independent, the correct answer would be `one_for_one` with each stage behind its own supervisor, not a wider blast radius.

## Pattern 3: ETS owned by a crashing worker, no heir, versus heir-protected or dedicated-owner ETS

- BAD: a session worker creates the session table in `init/1` with no heir:

```elixir
def init(_arg) do
  :ets.new(:sessions, [:named_table, :public, read_concurrency: true])
  {:ok, %{}}
end
```

The first time that worker crashes for any reason (a bad tenant payload will do), the table and every session in it vanish, and surviving readers crash with `ArgumentError` on a dead table. Table lifetime was an accident of process lifetime.

- GOOD (dedicated owner, preferred when the table is a cache or derived index): a tiny supervised owner whose only job is the table, rebuilt from source in `init/1` before readiness. GOOD (heir, when takeover must be instant): name the heir at creation and handle the transfer:

```elixir
:ets.new(:sessions, [:named_table, :protected, {:heir, HeirPid, :gift}])
def handle_info({:"ETS-TRANSFER", _tid, _from, _gift}, state), do: {:noreply, state}
```

Walkthrough: kill the owner in staging (Layer 3, walkthrough 4). With the heir, the table and its contents survive, the heir signals readiness, and readers never see a missing table. With the dedicated owner, a brief rebuild window is explicit and expected. Either way, the table's class (cache, derived index, authoritative) is written down, and authoritative state never lives only in ETS.

## Pattern 4: unbounded DynamicSupervisor versus bounded with explicit shedding

- BAD: one worker per websocket with no `:max_children`, spawned faster than clients connect. A reconnect storm fills the node until memory or the downstream connection pool is the limit, whichever fails first.
- GOOD: bound the supervisor to the resource it consumes, reject explicitly at capacity, and reap idle children:

```elixir
Supervisor.init([{DynamicSupervisor, name: MyApp.SessionSup, strategy: :one_for_one, max_children: 500}], strategy: :one_for_one)
```

At capacity, `DynamicSupervisor.start_child/2` returns `{:error, :max_children}`; surface that as a counted shed in telemetry and a fast rejection to the caller, never as a silent spawn anyway. Idle timeouts in each session child stop the bound filling with zombies.

## Pattern 5: tuned restart intensity versus max_restarts raised until the pain stops

- BAD: a child crashes in `init/1` because its config endpoint is wrong, and operations "fix" the trips by setting `max_restarts: 100, max_seconds: 5`. The node now hammers the dependency a hundred times per window, forever, and the real fault (bad config) is buried.
- GOOD: keep a finite, cost-aware budget, fix the boot path, and add backoff with jitter where the child reconnects or rehydrates:

```elixir
Supervisor.init(children, strategy: :one_for_one, max_restarts: 3, max_seconds: 5)
```

Walkthrough reasoning: cheap stateless workers tolerate the tight budget above; a child that rehydrates slowly needs a wider period so one slow boot is not counted as a storm. When the budget trips, the supervisor terminating all children and exiting is the design working: fix why the child dies at boot, verify with the crash-injection walkthrough, and only then consider whether the budget itself was mis-sized for the restart cost. Raising the budget is the last move, never the first.

## Pattern 6: singleton router versus PartitionSupervisor by key

- BAD: one registered `Router` GenServer serializes every lookup for the node. It is a throughput ceiling, its mailbox is everyone's backpressure problem, and its crash stalls every caller blocked in `handle_call`.
- GOOD: shard by key with `PartitionSupervisor` sized to the scheduler count, so a hot key saturates one partition and a crash restarts only that partition's membership:

```elixir
children = [
  {PartitionSupervisor, name: MyApp.Router, child_spec: {MyApp.RouterWorker, []}, partitions: System.schedulers_online()}
]
```

## Pre-Flight Anchor

Before accepting any supervision change, answer in order: what crashes, what must survive, what restarts together, where state is rehydrated from, what is bounded, what sheds at the bound, and what telemetry proves recovery. Kill the child in staging and watch the blast radius match the diagram. If the tree only works when nothing crashes, it does not work.
