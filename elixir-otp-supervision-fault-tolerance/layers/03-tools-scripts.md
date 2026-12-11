# Tools and Scripts for OTP Supervision Work

## 1. Mix Test, ExUnit Property Tests, and Dialyzer

- Run the focused suite first, then the full suite: `mix test test/my_supervisor_test.exs` for the touched tree, then `mix test` before claiming a fix. A supervision change that only passes on the happy path is untested.
- Compile with warnings visible: `mix compile --warnings-as-errors`. Unused aliases, variables, and function clauses in callbacks often mark a dead branch that was supposed to handle a crash path.
- Property-test callback invariants with StreamData (`ExUnitProperties`): generate valid and invalid inputs, call the function under test directly or through the worker, and assert the invariant or the error reply, never a half-mutated state.

```elixir
defmodule MyApp.WorkerPropertiesTest do
  use ExUnit.Case, async: true
  use ExUnitProperties

  property "invalid payload is rejected, state unchanged" do
    check all payload <- StreamData.string(:alphanumeric, min_length: 1),
              bad <- StreamData.integer() do
      assert {:error, _} = MyApp.Worker.validate(payload, bad)
    end
  end
end
```

- Use `start_supervised!/1` and `start_supervised/1` in tests so the test supervisor owns the tree under test and tears it down; hand-started linked processes leak between cases and mask restart bugs.
- Run Dialyzer after behavior changes: `mix dialyzer`. Treat a new warning in supervisor init, child specs, or a callback return as a finding to fix or explicitly justify, not noise. Keep a committed PLT in CI so the check is fast enough to actually run.
- Format and lint where configured: `mix format --check-formatted` and, if the project uses it, `mix credo`. Do not introduce rescue-all blocks just to silence a Dialyzer or Credo complaint.

## 2. Live Inspection: Observer, :sys, and Process Info

- Start the application interactively for live work: `iex -S mix`. In a release, use remote console (`bin/my_app remote`) or `livebook` attached to the node; never guess at tree shape from memory while the node is misbehaving.
- Open Observer with `:observer.start()`: the Processes tab sorts by reduction count, memory, and message queue length; a single process climbing the queue column is the first triage signal for mailbox buildup. The Applications tab shows which application and supervisor own a process.
- Read state safely, with a timeout, and know the cost: `:sys.get_state(pid, 5_000)` and `:sys.get_status(pid)` return state and callback status. `:sys.get_state/1` without a timeout can block forever against a process stuck in a long `handle_call`; always pass a timeout when the process is suspect. Never call `:sys.suspend/1` on a production singleton without a plan to resume it.
- Queue length without touching state: `Process.info(pid, :message_queue_len)` and `Process.info(pid, :current_function)`. `Process.info(pid, :messages)` is for staging only: it copies mailbox contents and is expensive and intrusive on a hot process.
- Registry and ETS lookups: `Registry.lookup(MyRegistry, key)` for who owns a name, `:ets.info(table_name, :owner)` for ETS ownership, and `:ets.info(table_name, :size)` for growth. A missing table (`ArgumentError`) in readers after an owner restart is evidence the owner/heir design is wrong (Layer 1, Rule 7).

## 3. Supervisor Triage Commands

Run these in order on a suspect supervisor; each narrows which subtree and child to inspect next.

```elixir
Supervisor.which_children(MyApp.Supervisor)
Supervisor.count_children(MyApp.Supervisor)
:sys.get_status(MyApp.Supervisor)
Supervisor.which_children(MyApp.PipelineSupervisor)
```

- `Supervisor.which_children/1` returns `{id, pid, type, modules}` per child: a `:restarting` or recently changed pid for the same id is the restart loop made visible. A child whose pid never changes while its siblings churn points at a wrong strategy (`one_for_all` where `one_for_one` was wanted).
- `Supervisor.count_children/1` gives `active`, `workers`, `supervisors`, and `specs`: an `active` count falling while `specs` stays constant means children are failing to start; a `specs` count climbing means a `DynamicSupervisor` or task fan-out is leaking children.
- Restart a single child without restarting the tree: `Supervisor.restart_child(MyApp.Supervisor, MyApp.Worker)` (defined child specs only). For dynamic children use `DynamicSupervisor.terminate_child/2` and start fresh; never kill a process and assume the supervisor will recreate a dynamic child it never knew about.
- Terminate and verify: `DynamicSupervisor.terminate_child(MyDynSupervisor, pid)` returns `:ok` only when the child is actually gone; read `Process.alive?(pid)` after a kill to confirm the exit took effect before drawing conclusions.

## 4. Telemetry and Log Signals for Restart Loops

- Emit and attach telemetry at boundaries: `:telemetry.attach_many(handler_id, [[:my_app, :child_restart], [:my_app, :supervisor_trip], [:my_app, :queue_depth], [:my_app, :call_timeout], [:my_app, :shed]], &MyApp.Telemetry.handle_event/4, %{})`. Keep measurements numeric (`count`, `queue_len`, `duration_ms`) and metadata low-cardinality (child id, service name), never raw payloads.
- Alert on rates, not single crashes: restarts per child per minute above a small threshold, intensity trips, queue depth rising across consecutive samples, and `DynamicSupervisor` child count pinned at `:max_children`. A single restart is normal operation; the same child restarting every few seconds is a boot-path fault (Layer 2, Skill 1).
- Read logs in causal order: the first crash report (reason and stacktrace) precedes supervisor restart reports; `GenServer` terminating lines name the callback and state. Search the log stream for one child id appearing repeatedly, and for `already_started` errors, which mean a name or registration still held by a surviving process.
- VM-level signals from `:erlang.statistics/1` (reductions, memory) and `:erlang.memory/0` distinguish a mailbox/memory leak from a pure restart loop: flat memory with churn means restarts; climbing memory with stable pids means accumulation.

## 5. Reproducible Crash-Injection Walkthroughs

Do every injection in a test or staging node first. Record the command, the expected blast radius, and the observed result; an undocumented kill proves nothing.

1. Kill one leaf child: resolve its pid from `Supervisor.which_children/1`, then `Process.exit(pid, :kill)` (`:kill` is untrappable, so it tests the supervisor, not the child's exit handling). Expected: only that child restarts (`one_for_one`), its pid changes, siblings keep their pids, readiness returns, and no telemetry restart storm follows. Verify with a second `which_children` call and a spot-check of rehydrated state.
2. Kill a mid-tree supervisor: `Process.exit(sup_pid, :kill)` on the inner supervisor only. Expected: the subtree restarts, outer siblings are untouched, and children re-register names without `already_started` errors. This is the test that a coupled group was correctly extracted behind its own supervisor.
3. Crash in `init/1` repeatedly: point the child at a deliberately broken config value in staging (missing table, bad endpoint) and watch boot failures. Expected: backoff with jitter, no full-rate hammering of the dependency, and an intensity trip that escalates loudly instead of looping forever. Fix the boot path, then re-run; do not raise the intensity budget to make the symptom pass.
4. Kill the ETS owner: `Process.exit(owner_pid, :kill)` where `owner_pid = :ets.info(table, :owner)`. Expected with a heir or dedicated owner: the table survives or is rebuilt before readiness, and readers get a designed answer, not `ArgumentError`. Expected with no heir: total table loss, which is the defect being demonstrated.
5. Flood a mailbox in staging: send synthetic casts faster than the consumer drains (`for _ <- 1..100_000, do: GenServer.cast(Worker, :tick)`), sampling `Process.info(pid, :message_queue_len)` throughout. Expected: depth hits the designed bound, shedding is counted in telemetry, and the producer (not the consumer restart) is where the fix lands.
6. Automate the kill in ExUnit: `start_supervised!`, capture the pid, `Process.exit(pid, :kill)`, then assert the supervisor reports a new alive pid and that a probe call returns rehydrated state. A crash-injection test that never runs in CI is a story, not a regression test.

## 6. Evidence Receipt for Supervision Work

Report: the supervisor tree inspected (`which_children` output), the exact crash reason, restart counts before and after, the injection command used, `mix test` and `mix dialyzer` exit codes, and whether children reached readiness. Name deviations explicitly; never claim recovery from a pid change alone.
