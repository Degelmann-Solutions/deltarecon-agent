# deltarecon-agent

An agent that explains release deviations. Given two results of a Life valuation chain, it
names the change inside a revision that causes each deviation. Every search step is a
deterministic command of [DeltaRecon](https://github.com/Degelmann-Solutions/deltarecon). The
agent only reads: it selects from the diff hunks of a revision and never writes code under
analysis. The program decides whether an explanation is complete, never the agent.

Status: the agent itself is not built yet. What the repository holds so far is the first piece
of evidence the build rests on, an adapter that lets DeltaRecon run a core someone else wrote.

## Folders

A user of the agent needs three things. None of them is in the repository yet:

| What | Where |
|---|---|
| The agent, the one installable package | not yet in the repository |
| The script that turns a walk result into a case list | `cases/`, not yet in the repository |
| The measurement code | not yet in the repository |

Everything else is the evidence of this build: the material the agent is developed and
measured on.

| What | Where |
|---|---|
| The adapter of each core: two classes for DeltaRecon's protocol, a worker, the stage lists, a domain text, the lock of the pinned environment, a fetch script. Three cores are planned; GETTSIM is the first. | `cores/<core>/` |
| The cut rule (the stretches of each core by commit hash) and the case lists | `cases/`, not yet in the repository |
| The tests of the adapters | `tests/cores/<core>/` |

Three folders are never committed: `repositories/` holds the clones of the cores,
`environments/` their pinned environments, and `runs/` the output of runs. No file of a core
is part of this repository. A core is named by repository URL and commit hash and fetched by
script.

The package of the agent and the folders `cores/` and `cases/` import nothing from each other.

## The GETTSIM adapter

`cores/gettsim/` connects [GETTSIM](https://github.com/ttsim-dev/gettsim), a model of the German
tax and transfer system, to DeltaRecon. It declares 16 stages, one per table of test input the
core ships at the first state of the development stretch. [DOMAIN.md](cores/gettsim/DOMAIN.md)
says what the results mean; the module text of `gettsim_adapter.py` says how a release is
named and run.

Fetch the clone and build the pinned environment once:

```
uv sync
uv run python cores/gettsim/fetch.py
uv run python cores/gettsim/build_environment.py
```

Then DeltaRecon runs a state of the core through the adapter:

```
uv run deltarecon request --revision 1f11c71 --stage gettsim_kindergeld --label first \
    --run-id kindergeld-first --output runs/kindergeld/first/request.json \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
uv run deltarecon run runs/kindergeld/first/request.json \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
```

`replay`, `regression`, `derive`, `walk` and `search` of DeltaRecon take the same two options.

## Tests

```
uv run pytest
uv run pytest -m real_core
```

The first command runs the default suite. It reads no file of a core and uses no network: the
adapter runs on a small history with a stand-in core that the tests write. The second command
runs the tests on the real core; it fetches the clone and builds the environment by script
when they are missing.

## Licence

Apache-2.0, see [LICENSE](LICENSE). The cores are the work of others under their own licences
and are not redistributed here.
