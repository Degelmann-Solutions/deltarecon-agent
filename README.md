# deltarecon-agent

An agent that explains release deviations. Given two results of a Life valuation chain, it
names the change inside a revision that causes each deviation. Every search step is a
deterministic command of [DeltaRecon](https://github.com/Degelmann-Solutions/deltarecon). The
agent only reads: it selects from the diff hunks of a revision and never writes code under
analysis. The program decides whether an explanation is complete, never the agent.

Status: the agent itself is not built yet. What the repository holds so far is the evidence the
build rests on: the adapters that let DeltaRecon run three cores, two that other people wrote and
a test bed of our own, the cut rule, which says which part of the history of each core serves
development and which part is held back, and the scripts that derive the cases of a stretch from
walks over it and make the clones to work on them.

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
probe that tests it, and the agent's command to read model points. The clones of limit 9 can be
made, see "The case lists"; no code gives them to an agent yet. The clipped clones described below
cannot stand in for them. All of them end at the last state of the development stretch: a case
that ends earlier would still show later revisions, and a held-back case is not in them.

The model points of a state can be read today through DeltaRecon: `model-points` writes the tables of
the state a run read, also with the rows of model points the run left out. Of these rows it leaves
out those that break a rule of the table, such as a repeated id, and names them. It is decided that
the agent's command will show only the rows of the model points of the run.

Two risks remain:

- The model may know GETTSIM and OasisLMF from its training. None of the limits changes that.
- Texts in diffs and commit messages can contain instructions to the model. Under the limits the
  damage is a worse search at most, because the agent cannot write and the program judges.

How a company protects its model points and results is its own decision; this repository gives no
recommendation.

## Folders

A user of the agent needs five things. Three of them are in the repository so far:

| What | Where |
|---|---|
| The agent, the one installable package | not yet in the repository |
| The script that turns the walks over a stretch into a case list | `cases/case_list.py` |
| The script that checks whether a selection of elements reproduces a case | `cases/check_selection.py` |
| The script that shortens all elements of a case to a selection that reproduces it | `cases/shorten_selection.py` |
| The measurement code | not yet in the repository |

Everything else is the evidence of this build: the material the agent is developed and
measured on.

| What | Where |
|---|---|
| The adapter of each core: two classes for DeltaRecon's protocol, a worker, the stage lists, a domain text, the lock of the pinned environment, the scripts that fetch the clone and build the environment. For `delib-testbed` also the model points and the script that finds those a stretch cannot use. | `cores/<core>/` |
| What every adapter does without knowing its core: reading the clone, the release identities and the history, fetching the clone, building the environment | `cores/shared/` |
| The cut rule (the stretches of each core by commit hash), the script that checks it, the script that makes the clipped clones and the script that makes the clones of the cases | `cases/` |
| The case list of the development stretch of each core | `cases/<core>/development.json` |
| The hash of each case list held back | `cases/`, not yet in the repository |
| The tests of the adapters and of the modules they share | `tests/cores/<core>/`, `tests/cores/shared/` |
| The tests of the cut rule and of the scripts in `cases/` | `tests/cases/` |

Four folders are never committed: `repositories/` holds the clipped clones of the cores,
`environments/` their pinned environments, `runs/` the output of runs, and `case-clones/` the
clones of the development cases. A clipped clone ends at the last state of the development
stretch of its core: it holds that state and its ancestors with every file, nothing later and no
remote. The full clones lie outside the working tree, in the folder `deltarecon-cores-clones`
beside the repository; the full check of the cut rule reads them. No file of a core is part of
this repository. A core is named by repository URL and commit hash. The fetch script of its
adapter makes its clipped clone, and so does the clip script of the cut rule, see "The cut rule".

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
the stage. `elements` splits a revision into its elements, and any subset of them runs on the state
before it. With `--older` and `--newer` it splits every revision between two states, and a selection
of their elements runs on the older state; the module text of `gettsim_adapter.py` says how.
`isolate` reads the folder of a walk or a search and searches the elements of one revision for a set
that reproduces its change of the result and no longer does without any one of its elements or any
one of its groups, the elements over all files that share an identifier.
`model-points` writes the model point tables of the state a recorded run read, and `breakdown`
breaks a comparison down by the attributes of its model points; neither needs the pinned
environment. [DOMAIN.md](cores/gettsim/DOMAIN.md) says what the tables hold.

## The OasisLMF adapter

`cores/oasislmf/` connects [OasisLMF](https://github.com/OasisLMF/OasisLMF), a framework that runs
catastrophe models, to DeltaRecon. It declares nine stages over the test folders the core ships at
the first state of the development stretch. A test folder is a small portfolio, for which the core
computes what the policies pay after one event and what is left of that after reinsurance.
[DOMAIN.md](cores/oasislmf/DOMAIN.md) says what the results mean and what a run cannot show; the
module text of `oasislmf_adapter.py` says how a release is named and run, that of
`oasislmf_worker.py` when a calculation counts as failed.

Make the clipped clone and build the pinned environment once. Beside the libraries the environment
holds the compiled programs of the core, which run on Linux on x86-64 only; some of the libraries
are built from source and need a C compiler.

```
uv run python cores/oasislmf/fetch.py
uv run python cores/oasislmf/build_environment.py
```

Then DeltaRecon runs a state as it does for GETTSIM, with the options of this adapter:

```
uv run deltarecon request --revision 75b1b6b --stage oasislmf_insurance_conditions --label first \
    --run-id conditions-first --output runs/conditions/first/request.json \
    --engine oasislmf_adapter:OasislmfAdapter --engine-path cores/oasislmf
uv run deltarecon run runs/conditions/first/request.json \
    --engine oasislmf_adapter:OasislmfAdapter --engine-path cores/oasislmf
```

`--workers` is the number of calculations at a time, each of one test folder at one loss factor; it
changes no value. All nine stages of one state take three to five minutes on 24 threads. The first
run of a state takes longer, because it compiles functions of the core. The adapter keeps them in
`packages/` below the environment, about 10 MB for each state whose code differs. That folder may be
deleted while no run is active.

From state 41 of the stretch on, counted from 0, the core has moved or deleted many of these test
folders. A later state therefore runs on the inputs of the first one: `regression`, `walk`, `search`
and `isolate` hold them when they start from a run of the first state. `request` takes the inputs of
the state it names and is rejected where folders are missing, unless `--input-data-from` names the
record of a run on the inputs of the first state. "The inputs of later states" in
[DOMAIN.md](cores/oasislmf/DOMAIN.md) names these states and what to do.

## The delib-testbed adapter

`cores/delib_testbed/` connects our own test bed,
[`delib-testbed`](https://github.com/Degelmann-Solutions/delib-testbed), to DeltaRecon. The core holds
monthly projections of ten German life insurance products for modelx, built from lifelib; the
adapter declares ten stages, one per product.
[DOMAIN.md](cores/delib_testbed/DOMAIN.md) says what the results mean; the module text of
`delib_testbed_adapter.py` says how a release is named and run, that of `delib_testbed_worker.py`
when a model point counts as failed.

The model points are part of this repository, not of the core: `cores/delib_testbed/points/` holds a
stock of 2,000 per product, drawn by a generator. None of them is a real contract. The stock is the
same at every state, so between two states only the code and the tables of the core differ. A run of
DeltaRecon in which one model point fails has no result. A stretch therefore leaves out the points
that fail at one of its states; 19,025 of 20,000 stay on the development stretch.
`points/development.json` names the others with the state and the message of the core.
`find_points.py` wrote it before any walk, and is needed again only for another stretch or
another stock.

Make the clipped clone and build the pinned environment, which holds the model points, once:

```
uv run python cores/delib_testbed/fetch.py
uv run python cores/delib_testbed/build_environment.py
```

Then DeltaRecon runs a state with the options of this adapter:

```
uv run deltarecon request --revision 3efd34e --stage testbed_sofortrente --label first \
    --run-id sofortrente-first --output runs/sofortrente/first/request.json \
    --engine delib_testbed_adapter:DelibTestbedAdapter --engine-path cores/delib_testbed
uv run deltarecon run runs/sofortrente/first/request.json \
    --engine delib_testbed_adapter:DelibTestbedAdapter --engine-path cores/delib_testbed
```

`--workers` is the number of processes that share the model points; it changes no value. With
four processes a run takes ten seconds to one minute, by stage. A run of the largest stage,
`testbed_riester_rente`, writes about 200 MB and needs 4 GB of memory.

No revision of the core holds the model points of a run, so no release names `input_data` and a walk
has no inputs to hold. The digest of the model points is part of `engine_version` instead. For the
same reason `model-points` and `breakdown` need the pinned environment here.

## The cut rule

[cases/cut_rule.toml](cases/cut_rule.toml) says which part of the history of each core serves
the development of the agent and which part is held back to measure it. Per core, GETTSIM,
OasisLMF and `delib-testbed`, the rule names three stretches, `development`, `measurement` and `acceptance`, oldest first, and a target length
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

## The case lists

A case list names the deviations of a stretch that the agent is given to explain. Nobody picks them:
DeltaRecon walks the stretch, which runs every state of it, and a script derives the list from the
walk results and the cut rule. Walk every stage the adapter declares, including those without a
deviation. Use all model points and hold the input data of the first state of the stretch for every
run; the releases of `delib-testbed` name none, so there is nothing to hold. These commands walk one of the 16 stages of GETTSIM on its development stretch.

```
STAGE=gettsim_kiz
OUT=runs/gettsim/development/$STAGE
uv run deltarecon request --revision 1f11c71fc0f63f6160fbae065bb7bd73c6a6aaa3 --stage $STAGE \
    --label first --run-id $STAGE-first --output $OUT/first/request.json \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
uv run deltarecon run $OUT/first/request.json \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
uv run deltarecon regression $OUT/first/run-record.json \
    --revision a915aaed9539b6090d61d357af70584210e50d57 --label last --output $OUT/last \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
uv run deltarecon walk $OUT/first/run-record.json $OUT/last/run/run-record.json --output $OUT/walk \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
```

`regression` ends with exit status 1 when the two ends deviate. The run id and the labels are part
of the walk result, and a case list names each walk result by hash, so a walk that is to be compared
with a list keeps them as they are here. Repeat the commands with each stage as `STAGE` before
making the list and the clones. For another core take its stages, the two ends of its stretch from
the cut rule and the two options of its adapter. The nine stages of OasisLMF take about eight hours on
24 threads. Stages do not depend on each other and may be walked at the same time, with `--workers`
sharing the threads among them. The ten stages of `delib-testbed` take five and a half hours when
five are walked at a time with four processes each. A walk keeps the result of every state: those of
`delib-testbed` fill 190 GB, those of one stage up to 44 GB. They may lie in any folder that has a
folder per stage; `cases/case_list.py` takes it as `--walks`. It reads all of them again, which takes two
hours and 18 GB of memory for `delib-testbed`.

```
uv run python cases/case_list.py gettsim development \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
uv run python cases/case_clones.py cases/gettsim/development.json
```

`cases/case_list.py` requires one walk per declared stage and checks each walk against the recorded
runs, the adapter and the first-parent chain of the stretch. A missing stage, a subset of model
points or other input data stops the command before it writes a list. A walk must account for every
state between its two ends. An inner state that did not run has a finding in the walk.

If an end of the stretch does not run for a stage, walk from the first state that runs to the last
one that runs. For **each** state outside this walk, keep the full run in
`$OUT/did-not-run/<number>/`, numbered from 0 at the start of the stretch, without leading zeros.
Keep `run-record.json` and the request and response it names. Only a run with outcome `failed` or
`error` on that stage and revision, with all model points, no target and no enabled changes, counts
as evidence. The script checks the hashes and the release identities. All these runs and both
recorded ends of the walk still use the input data of state 0, even if it failed. To make a request
for a later state on those inputs, name the record of a succeeded run of the stage on them with
`request --input-data-from`. While there is none, use the adapter's `describe` with that state as
`revision` and the commit of state 0 as `input_revision` for the `release` in the request.

The script compares the results of the two end states of each section of the cut rule without
running the core. A case is one quantity of one stage that deviates between them. The quantities
that deviate together share a `group`. A boundary whose state does not run for a stage moves, as the
rule says, and the list names every failure and move. The merged sections of the rule stand in a list of their
own. Per case the list gives the end states, the size of the deviation, the steps of the walk that
change the quantity, the revisions that change the input data the walk holds, whose effect no result
shows, and features that are counts alone. The steps are not the answer to a case: two of them may
cancel each other. No commit message, author, file name or diff of a core enters the list. The
module text of the script describes every member.

One feature is the number of elements of each contributing revision: the changes inside it that a
search can select, without those of the input data the walk holds. It says how much there is to
search inside the revision, as the number of revisions does for the section. To count them the script
asks the adapter which files the revision changes; that is why it takes `--engine` and
`--engine-path` like the commands of DeltaRecon.

[cases/gettsim/development.json](cases/gettsim/development.json) is the list of the development
stretch of GETTSIM. It holds one case: in the first of the two sections one quantity of one of the
16 stages deviates. The merged sections show the same deviation once more.

[cases/oasislmf/development.json](cases/oasislmf/development.json) is the list of the development
stretch of OasisLMF. It holds three cases, all in `loss_il`: one in the first of the five sections of
`oasislmf_insurance_conditions`, and one each in the second and the fourth of `oasislmf_insurance`. The
other seven stages have none. One revision contributes to each case. Over the whole stretch both
revisions of `oasislmf_insurance` contribute, and at one model point the later one takes back what the
earlier one changed.

[cases/delib-testbed/development.json](cases/delib-testbed/development.json) is the list of the
development stretch of `delib-testbed`. It holds 109 cases in 15 groups. In eleven groups one revision
contributes. The other four belong to the endowment insurance, `testbed_kapitallebensversicherung`: in
the sections 2, 5, 6 and 7 of the seven, 5, 4, 19 and 18 revisions contribute. The sections 1 and 4 have
no case, nor has the stage `testbed_sofortrente`. In section 3 a revision takes back at 46 model points
of `testbed_klassische_rentenversicherung` what one in section 2 changed at 195, so over the whole
stretch 149 deviate. In section 2 of the endowment insurance 5 of the 13 cases are cases only
because one of the two states has months the other lacks; the values there are 0.

The same walk results give the same bytes. The script writes a new list or accepts one that holds
these bytes, and never replaces another. A list names the walk results and the cut rule by hash,
DeltaRecon by commit, and the commit of this repository that last changed the script, the rule, the
adapter or the modules in `cores/shared/`; the script refuses to run while one of these holds a
change that is not committed. It cannot establish which commits of DeltaRecon and the adapter ran
the walks. After a change of either that can move a result, walk again.

`cases/case_clones.py` makes the clones of limit 9: one per state at which a case of the list ends,
one over merged sections included, under its full hash in `case-clones/<core>/`. Such a clone holds
that state and its ancestors with every file, nothing later and no remote. It is fetched from the
clone of the core at hand, without network. As with the clipped clones, a right clone that exists is
accepted and any other folder is refused with the reason.

For a held-back stretch the walk folders, the list and the clones lie outside the working tree. Both
scripts then have no default folders, refuse any of the three inside it, and read the full clone of
the core. The first prints the number of cases and the hash of the list, the second the number of
clones; only an error can name more, such as a stage or a state. DeltaRecon's `regression` prints
what deviates and its `walk` every revision that contributes, so for a held-back stretch their output
goes to files outside the working tree as well.

## What counts as an explanation

The rule is decided and has two conditions. `cases/check_selection.py` checks the first one, that the
selection reproduces the case; the check of the second one, that no smaller selection does, is still
to be built. DeltaRecon 0.3.0 runs what both have to check: `elements --older --newer` splits every revision between the two ends of a case, and a
run applies any selection of these elements to the older end. When an element was made on lines that
an earlier one wrote and the selection leaves that one out, the run is rejected with
`elements_not_applicable`. Such a selection does not reproduce the case.

An answer selects elements by revision and element ID. Together they must reproduce the deviation
of the whole case. Starting at the older end, take only those changes, in revision order, on the
inputs of the walk. The target quantity must agree with the newer end under the case tolerance at
every model point and period, including coordinates that did not change. Added and removed
coordinates must match too. Equal sums alone prove nothing about the individual values.

The selection must be inclusion-minimal. No proper subset may reproduce the case by the same test.
Any selection meeting both conditions is right, so the list holds no model answer. A change and a
later reversal can cancel across revisions. If leaving out both still explains the case, the answer
with both fails even when leaving out either one alone would change the result.

In DeltaRecon 0.3.0, `isolate` looks within one revision for a set that no longer reproduces the change
without any one of its elements or any one of its groups, the elements over all files that share an
identifier. That is less than the rule asks for. Testing single omissions or chosen groups can
disprove an answer. To confirm it, the program must rule out every proper subset over the whole
case. Use the same verifier for all methods. An incomplete proof leaves the answer unconfirmed and
does not count as a success.

`cases/check_selection.py` takes a case list, a selection and the run records of the two ends of the
case. The selection is a JSON document, whoever wrote it:

```
{"document": "selection", "target": "<id of a case or of a group>", "elements": ["<element ID>", ...]}
```

An element ID starts with the revision, as `elements` and `isolate` write it. For a group the same
selection has to reproduce every quantity of its cases.

```
uv run python cases/check_selection.py cases/gettsim/development.json selection.json \
    --older <run folder of the older end>/run-record.json \
    --newer <run folder of the newer end>/run-record.json --output runs/check \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
```

The records are full runs of the two ends, made with `request` and `run` or with `regression`, on the
input data of the first state of the stretch. The script first requires that they differ exactly as the
list says. It then runs the selection once on the older end and compares it with the newer one. The exit
status is 0 when the selection reproduces the target, 1 when it does not, and 2 when there is no
verdict. Status 0 does not confirm an explanation: the result says that minimality is not checked. Lists
of held-back stretches are refused so far.

What `isolate` selects in each contributing revision need not reproduce the case when put together.
`isolate` runs a revision on the state right before it, which already holds the changes of every earlier
revision. The selection runs on the older end and may lack one of them that changes no result by itself,
such as a new function a later element calls.

`cases/shorten_selection.py` searches the whole case instead. It takes the same records and options, and
the id of a case or a group in place of the selection:

```
uv run python cases/shorten_selection.py cases/gettsim/development.json <id of a case or of a group> \
    --older <run folder of the older end>/run-record.json \
    --newer <run folder of the newer end>/run-record.json --output runs/shorten \
    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim
```

It starts with every element between the two ends and leaves out revisions, then groups of elements that
share an identifier, then single elements, then the elements that change one same identifier, as long as
the rest still reproduces the target. Elements that
no longer apply once an earlier one is gone are left out with it. It ends when none of these
units can go, and writes the selection in the form `cases/check_selection.py` reads. This rules
out many smaller selections, not all of them, so the second condition stays open here too. Each set of
elements that is tried is one full run of the stage.

## Tests

```
uv run pytest
uv run pytest -m real_core
```

The first command runs the default suite. It reads no file of a core and uses no network: each
adapter and its scripts run on a small history with a stand-in core that the tests write, and the
scripts in `cases/` on small histories of their own, the case list on walks of a small core the tests
bring along. The second command runs the tests on the real cores, one walk over the development
stretch of GETTSIM included; it makes the clipped clones and builds the environments by script when
they are missing. A folder behind it restricts it to one core, for example `tests/cores/gettsim`.
The tests of OasisLMF compute all its stages four times and take about 25 minutes on 24 threads.
Those of `delib-testbed` take about 40 minutes one after another, and about ten when several
processes share the stages, for example `-k sofortrente`.

## Licence

Apache-2.0, see [LICENSE](LICENSE). GETTSIM and OasisLMF are the work of others under their own
licences. `delib-testbed` is our own test bed, built from lifelib, under its own licence. None of
them is redistributed here.
