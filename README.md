# deltarecon-agent

An agent that explains release deviations. Given two results of a Life valuation chain, it
names the change inside a revision that causes each deviation. Every search step is a
deterministic command of [DeltaRecon](https://github.com/Degelmann-Solutions/deltarecon). The
agent only reads: it selects from the diff hunks of a revision and never writes code under
analysis. The program decides whether an explanation is complete, never the agent.

Status: the agent itself is not built yet. What the repository holds so far is the evidence the
build rests on: an adapter that lets DeltaRecon run a core someone else wrote, and the cut
rule, which says which part of the history of each core serves development and which part is
held back.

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
| The cut rule (the stretches of each core by commit hash) and the script that checks it | `cases/` |
| The case lists of the development stretches, and the hash of each case list held back | `cases/`, not yet in the repository |
| The tests of the adapters | `tests/cores/<core>/` |
| The tests of the cut rule | `tests/cases/` |

Three folders are never committed: `repositories/` holds the clones of the cores,
`environments/` their pinned environments, and `runs/` the output of runs. No file of a core
is part of this repository. A core is named by repository URL and commit hash. It gets a fetch
script with its adapter; until then its history is cloned with Git, see "The cut rule".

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

## The cut rule

[cases/cut_rule.toml](cases/cut_rule.toml) says which part of the history of each core serves
the development of the agent and which part is held back to measure it. The three cores are
GETTSIM, [OasisLMF](https://github.com/OasisLMF/OasisLMF) and
[`delib-testbed`](https://github.com/Degelmann-Solutions/delib-testbed). Per core the rule names
three stretches, `development`, `measurement` and `acceptance`, oldest first, and a target length
by which every stretch is cut into sections. A stretch is the first-parent chain from its last
commit back to its first one; the rule gives both commits and the number of revisions. Its
header says how it counts, what each set is for, what happens when a state does not run, and
what may still change.

`cases/cut_rule.py` checks the rule against the clones and derives the sections from it, before
any move for a state that does not run. It prints every section of each stretch with its
revisions and its first and last commit, then every commit of the stretch, and stops at the
first error. It reads the clones without network.
GETTSIM is cloned by the fetch script of its adapter; the two cores without an adapter yet are
cloned with Git, history only:

```
uv run python cores/gettsim/fetch.py
git clone --filter=blob:none --no-checkout https://github.com/OasisLMF/OasisLMF repositories/oasislmf
git clone --filter=blob:none --no-checkout https://github.com/Degelmann-Solutions/delib-testbed repositories/delib-testbed
uv run python cases/cut_rule.py
```

Names of cores as arguments restrict the check to these cores, for example
`uv run python cases/cut_rule.py gettsim`.

## Tests

```
uv run pytest
uv run pytest -m real_core
```

The first command runs the default suite. It reads no file of a core and uses no network: the
adapter runs on a small history with a stand-in core that the tests write, and the script of
the cut rule on a small history of its own. The second command runs the tests on the real
core; it fetches the clone and builds the environment by script when they are missing.

## Licence

Apache-2.0, see [LICENSE](LICENSE). GETTSIM and OasisLMF are the work of others under their own
licences. `delib-testbed` is our own test bed, built from lifelib, under its own licence. None of
them is redistributed here.
