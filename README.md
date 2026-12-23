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

## Limits

The limits say what the agent may see and do, and who decides that it is done. They are decided,
and the agent will be built against them. None of them is enforced today, because there is no
agent yet.

A case is one deviation to explain. Its two end states are the states of the core that the older
and the newer result were calculated on. An episode is the work of the agent on one case, from the
first call to the model to the end of the search. A run is the calculation of one state, or of one
subset of a revision, by DeltaRecon. The program is everything that is not the model: the loop that
calls the model, DeltaRecon, the counter of the runs, and the probe of limit 4.

1. **Read only.** The agent selects from the diff hunks of a revision and never writes code.
2. **No terminal.** The model gets named commands only: read, search, run a state, run a subset
   by element ID. With a terminal it could start the core past the counter, and counted runs are
   the measure.
3. **No network for the tools.** Only the loop talks to the model, and the address of the model
   is a setting.
4. **Enforced by the environment, not by the prompt.** Writing and network access are blocked by
   technical means. A probe attempts both before every episode; if either succeeds, the episode
   does not start. The means planned here is bubblewrap; the limit does not depend on it.
5. **Model points and results are readable,** down to the single contract. The agent needs both.
6. **The program judges.** Whether the deviation is fully explained is decided by the program,
   never by the agent.
7. **The program counts the budget.** When it is used up, the interval search of DeltaRecon takes
   over the open intervals. Reported are the total cost per case, the runs of this fallback
   included, and the share of cases that needed it.
8. **Only requested states.** The agent sees the results of the states and subsets it requested
   and of the two end states. The folder of an existing walk and the case lists are out of its
   reach.
9. **Nothing later than the case.** The agent works on a clone that ends at the last state of its
   case.

Not built yet, besides the agent itself: the enclosure that blocks writing and network access, the
probe that tests it, a clone for each case, and the agent's command to read model points. The
clipped clones described below cannot stand in for the clone of a case. All of them end at the
last state of the development stretch: a case that ends earlier would still show later
revisions, and a held-back case is not in them.

The model points of a GETTSIM state can be read today through DeltaRecon: `model-points` writes
the tables of the state a run read, also with the rows of model points the run left out. Of these
rows it leaves out those that break a rule of the table, such as a repeated id, and names them. It
is decided that the agent's command will show only the rows of the model points of the run.
OasisLMF and `delib-testbed` have no adapter yet, so their model points cannot be read.

Two risks remain:

- The model may know GETTSIM and OasisLMF from its training. None of the limits changes that.
- Texts in diffs and commit messages can contain instructions to the model. Under the limits the
  damage is a worse search at most, because the agent cannot write and the program judges.

How a company protects its model points and results is its own decision; this repository gives no
recommendation.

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
| The cut rule (the stretches of each core by commit hash), the script that checks it and the script that makes the clipped clones | `cases/` |
| The case lists of the development stretches, and the hash of each case list held back | `cases/`, not yet in the repository |
| The tests of the adapters | `tests/cores/<core>/` |
| The tests of the cut rule | `tests/cases/` |

Three folders are never committed: `repositories/` holds the clipped clones of the cores,
`environments/` their pinned environments, and `runs/` the output of runs. A clipped clone ends
at the last state of the development stretch of its core: it holds that state and its ancestors
with every file, nothing later and no remote. The full clones lie outside the working tree, in
the folder `deltarecon-cores-clones` beside the repository; the full check of the cut rule reads
them. No file of a core is part of this repository. A core is named by repository URL and
commit hash. The fetch script of its adapter makes its clipped clone; for a core without an
adapter the clip script of the cut rule does, see "The cut rule".

The package of the agent and the folders `cores/` and `cases/` import nothing from each other.

## The GETTSIM adapter

`cores/gettsim/` connects [GETTSIM](https://github.com/ttsim-dev/gettsim), a model of the German
tax and transfer system, to DeltaRecon. It declares 16 stages, one per table of test input the
core ships at the first state of the development stretch. [DOMAIN.md](cores/gettsim/DOMAIN.md)
says what the results mean; the module text of `gettsim_adapter.py` says how a release is
named and run.

Make the clipped clone and build the pinned environment once:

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

`replay`, `regression`, `derive`, `walk`, `search`, `isolate`, `elements`, `model-points` and
`breakdown` of DeltaRecon take the same two options. A walk or a search that holds the input data
names the revisions whose change of a table it does not show, and which of them change the table of
the stage. `elements` splits a revision into its elements, and any subset of them runs on the
state before it; the module text of `gettsim_adapter.py` says how. `isolate` reads the folder of a
walk or a search and searches the elements of one revision for a set that reproduces its change of
the result and no longer does without any one of its elements or any one of its groups, the elements
over all files that share an identifier.
`model-points` writes the model point tables of the state a recorded run read, and `breakdown`
breaks a comparison down by the attributes of its model points; neither needs the pinned
environment. [DOMAIN.md](cores/gettsim/DOMAIN.md) says what the tables hold.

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

The clones lie in two places. `repositories/` holds clipped clones, which end at the last state
of the development stretch, so that the held-back history cannot be read there by accident.
`cases/clip_clones.py` makes them from the rule; the fetch script of an adapter makes the same
clone for its core, and each script accepts the clone of the other. Neither changes a folder
that exists: a clipped clone that is right is accepted without network, anything else is
refused with the reason. On the clipped clones `--development` checks the development stretch
alone:

```
uv run python cases/clip_clones.py
uv run python cases/cut_rule.py --development
```

The full check of all three stretches reads the full clones in `deltarecon-cores-clones` beside
the repository, outside the working tree. They are cloned with every file and without a working
tree:

```
git clone --no-checkout https://github.com/ttsim-dev/gettsim ../deltarecon-cores-clones/gettsim
git clone --no-checkout https://github.com/OasisLMF/OasisLMF ../deltarecon-cores-clones/oasislmf
git clone --no-checkout https://github.com/Degelmann-Solutions/delib-testbed ../deltarecon-cores-clones/delib-testbed
uv run python cases/cut_rule.py --repositories ../deltarecon-cores-clones
```

Names of cores as arguments restrict either script to these cores, for example
`uv run python cases/cut_rule.py --development gettsim`.

## Tests

```
uv run pytest
uv run pytest -m real_core
```

The first command runs the default suite. It reads no file of a core and uses no network: the
adapter and its fetch script run on a small history with a stand-in core that the tests write,
and the scripts of the cut rule on small histories of their own. The second command runs the
tests on the real core; it makes the clipped clone and builds the environment by script when
they are missing.

## Licence

Apache-2.0, see [LICENSE](LICENSE). GETTSIM and OasisLMF are the work of others under their own
licences. `delib-testbed` is our own test bed, built from lifelib, under its own licence. None of
them is redistributed here.
