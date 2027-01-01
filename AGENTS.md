<!-- Verified 2026-12-23 against c0b83df. -->

## deltarecon-agent

An agent that explains release deviations: given two results of a Life valuation chain, it names the change inside a revision that causes each deviation, using deterministic commands of DeltaRecon (`Degelmann-Solutions/deltarecon`) for every search step. Python, uv. Open source (Apache-2.0); the build plan is private and not part of this repository.

## Policy

- Write everything in the repository in English: code, comments, docs, commit messages. The conversation may be German; it never changes the language of artifacts.
- This repository is public. Never name insurers, vendors, clients, or anything from client work; never commit BMad files, planning output, or `.input/` material. Summarize planning decisions in English; never copy them verbatim.
- Never commit files or diff hunks of an analysed repository, whatever its licence. Reference them by repository URL and commit hash. Under `repositories/`, which Git ignores, lie only clipped clones, which end at the last development state: make them with the fetch script of the adapter or with `uv run python cases/clip_clones.py`, never as a full, partial or shallow clone. The full clones lie outside the working tree in `../deltarecon-cores-clones`, cloned with the command in the README.
- Never push to `main`; every change goes through a pull request.
- Steps that act outside the working tree (pushing, opening PRs, creating repositories, changing visibility, publishing) run only in the main session and only after the maintainer says go. A delegated agent never runs them.
- The go for a pull request covers the repairs that its checks need. The session that opened it waits until the checks on GitHub have finished, repairs the cause of a failure, and pushes the repair without asking again, until every check is green. It never merges. It stops and asks the maintainer when a check would turn green only by skipping a test or by overwriting a pinned value, or when two repairs of the same cause have failed. `gh pr checks <number> --watch` waits for the checks; a cloud session cannot run it and reads `gh api "repos/{owner}/{repo}/commits/<sha>/check-runs"`.
- Model runs (episodes, measurement runs) are free to start while they are billed through the subscription. Ask before any run billed per token through an API key.
- Changes to the step command or the apply-subset command go into the DeltaRecon repository, never into a copy here.

## Running and verifying

- Python `==3.14.9` with uv, as in DeltaRecon. `uv sync` installs pytest and DeltaRecon at a pinned revision. Run tools through `uv run`, never a bare `python` or `pytest`.
- `uv run pytest` runs the default suite. It reads no file of a core and uses no network.
- `uv run pytest -m real_core` runs the tests on the real cores; a folder behind it, `tests/cores/<core>`, restricts it to one core. They need the clipped clone and the pinned environment of the core; the test session creates both with `uv run python cores/<core>/fetch.py` and `uv run python cores/<core>/build_environment.py`. The environment of OasisLMF needs Linux on x86-64 and a C compiler. On 24 threads the tests of OasisLMF take about half an hour: start them in the background. Those of `delib-testbed` take about 40 minutes in one process and ten when five processes share the products (`-k sofortrente`); each process needs up to 9 GB of memory.
- Run a core through DeltaRecon with the options of its adapter on `uv run deltarecon request`, `run`, `replay`, `regression`, `derive`, `walk`, `search`, `isolate`, `elements`, `model-points` or `breakdown`: `--engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim` for GETTSIM, `--engine oasislmf_adapter:OasislmfAdapter --engine-path cores/oasislmf` for OasisLMF, `--engine delib_testbed_adapter:DelibTestbedAdapter --engine-path cores/delib_testbed` for `delib-testbed`.
- Do not run the default suite twice on the same commit. GitHub runs it on every push to a branch with a pull request, so the session runs only the tests that the change can affect. A branch without a pull request gets no run on GitHub: there the session runs the suite once for code changes, on the last commit, also after an amend, a rebase, or a squash. A commit that only touches docs or data does not need it. The exception is `cases/cut_rule.toml`: the suite pins its stretches. After a change there, also run the full check `uv run python cases/cut_rule.py --repositories ../deltarecon-cores-clones`, which checks the rule against the full clones; the suite does not. On the clipped clones under `repositories/` only `uv run python cases/cut_rule.py --development` runs.
- GitHub does not run the tests on the real cores. Run them in the session when a change touches what they cover.
- Change the text of a pull request with `gh api -X PATCH "repos/{owner}/{repo}/pulls/<number>" -F body=@<file>`, never with `gh pr edit`: here that command fails on a GraphQL error about Projects (classic) and changes nothing.

## Conventions that differ from defaults

- Add a trailer `Step: N` when a commit advances a step of the build process. N is the step number from 1 to 15; ask the maintainer if unsure. Other commits carry no trailer.
- The agent only reads. It selects from the existing diff hunks of a revision and never writes or edits code under analysis.
- The program decides whether an explanation is complete, never the agent or another model. The rule it applies stands under "Cores and cases".
- The limits of the agent stand in the README, section "Limits". Never describe a limit as enforced before code enforces it; say that it is decided.
- Never give the model a terminal. Give it named commands only: read, search, run a state, run a subset by element ID. With a terminal it could start the core past the counter, and counted runs are the measure.
- Never give the tools of the agent network access. Only the loop talks to the model, and the address of the model is a setting.
- Block writing and network access by the environment, never by the prompt alone. A probe attempts both before every episode; if either succeeds, the episode does not start.
- Let the agent read model points and results down to the single contract; never cut them down to aggregates.
- Count the budget in the program, never in the prompt. When it is used up, the interval search takes over the open intervals; report the total cost per case, the runs of this fallback included, and the share of cases that needed it.
- Show the agent results only of the states and subsets it requested and of the two end states. Keep the folders of existing walks and the case lists out of its reach.
- Let the agent work on a clone that ends at the last state of its case. Never use a clipped clone under `repositories/` for this: it ends at the last development state, not at the last state of the case.
- Commands address elements by ID only ("apply these IDs"), never by hunk text, so that a syntactic mode can be added later without a rebuild.
- When contract text, README, or a comment describes behaviour, change it in the same commit as the code and check it against the code.

## Known pitfalls

- Never overwrite a pinned expected value to make a test pass.
- Use actuarial terms only for actuarial objects. Never call a result change a premium contribution ("Beitrag"). Say "change analysis" ("Veränderungsanalyse"), never "movement analysis". Say "core" for the code that computes and "adapter" for the class that connects a core to DeltaRecon. Write "engine" only where an identifier of DeltaRecon says it: `--engine`, `--engine-option`, `engine_version`, the protocol class `Engine`.
- Actuarial semantics are confirmed with the maintainer before the build, never inferred. This covers the time basis, quantity names, and what counts as a parameter. For a Life valuation chain the time basis is one projection time for all model points, starting at the valuation date. A core of another kind declares its own in its domain text, `cores/<core>/DOMAIN.md`: for GETTSIM a model point has one period, the calendar year of its row, and the year is part of its id; for OasisLMF it has one period, the event, and the loss factor is part of its id. For `delib-testbed`, a Life core, the periods are the months from the first one the core computes for the model point. Whatever an insurer sets is a parameter, even when it sits in code; OasisLMF is the one exception, see "Cores and cases". For the adapter of a core the class of a change follows the path it touches, and the domain text says so: a value set by law that stands in a module of the GETTSIM core counts as code, and so does a value an insurer sets that stands in a formula of `delib-testbed`.
- Never assume a lab setting. In practice, two results come first, often only aggregated. Many changes are intended, there is no reference, and every input may change between runs.
- Make the test bed harder only by making it more realistic, never by withholding what the agent would have in a real development environment (file names, line counts, commit messages).
- Before stating what DeltaRecon, a core or a model does, read the code. A claim without that check has been wrong before.

## Cores and cases

The agent is developed and measured on three cores: GETTSIM and OasisLMF, which other people wrote, and `delib-testbed`, our own test bed built from lifelib. What belongs to that work, where it lies, and whether it is in Git:

| What | Where | In Git |
|---|---|---|
| Adapter of a core: the classes for DeltaRecon's protocol, the worker, the stage lists, the domain text, the lock of each pinned environment, the scripts that fetch and build | `cores/<core>/` | yes |
| What every adapter does without knowing its core, shared by all of them: reading the clone, the release identities and the history (`git_core.py`), fetching the clone (`clone_fetch.py`), building the environment (`environment_build.py`) | `cores/shared/` | yes |
| Tests of an adapter, and of the shared modules | `tests/cores/<core>/`, `tests/cores/shared/` | yes |
| Tests of the cut rule and of the scripts in `cases/` | `tests/cases/` | yes |
| Clipped clone of a core, which ends at the last development state | `/repositories/` | no |
| Full clone of a core, for the full check of the cut rule | `../deltarecon-cores-clones/`, outside the working tree | no |
| Pinned environment of a core | `/environments/` | no |
| Cut rule (the commits that bound each stretch of a core), the script that checks it, the script that makes the clipped clones, the script that derives a case list from the walks over a stretch, the script that makes the clones of the cases, the script that checks whether a selection reproduces a case, and the script that shortens all elements of a case to such a selection | `cases/` | yes |
| Case list of a development stretch, `development.json`: `uv run python cases/case_list.py <core> development --engine <module>:<class> --engine-path cores/<core>` | `cases/<core>/` | yes |
| Output of a development stretch: walk folders and runs | `runs/<core>/development/<stage>/`, or another folder outside the working tree that `cases/case_list.py` is given as `--walks`; those of `delib-testbed` fill 190 GB | no, only the hash of each walk result, in the case list |
| Clones for the development cases, one per state at which a case ends: `uv run python cases/case_clones.py cases/<core>/development.json` | `/case-clones/` | no |
| Case lists of the held-back sets | outside the working tree | no, only the hash of each list |
| Output and transcripts of the held-back sets, and the clones for their cases | outside the working tree | no |

- Package boundary: only the agent is installable. Nothing under `cores/` or `cases/` is part of the package or a dependency of it, the agent imports neither, and neither imports the agent. The measurement code is the one place that imports both sides.
- What an adapter does without knowing its core goes into `cores/shared/`, never into a second copy. An adapter and its scripts add that folder at the end of `sys.path` themselves, never `cores/`, whose folders are named like the packages of the cores. A change there that can change a result raises `ADAPTER_VERSION` in every adapter.
- OasisLMF is the exception to the rule that whatever an insurer sets is a parameter: the terms of the policies and the reinsurance programme stand in the input files of its test folders and count as `data`, its rule tables in `oasislmf/_data/` count as `code`, and nothing counts as `parameter`. The maintainer decided this, and the domain text says so.
- The model points of `delib-testbed` come from this repository, `cores/delib_testbed/points/`, never from the core. They are generated; never add a row from anywhere else. One stock serves every stretch, and a stretch leaves out the points that fail at one of its states: `find_points.py` writes them to `points/<stretch>.json` before the first walk of the stretch, and the environment is built again afterwards. The file of a held-back stretch stays outside the working tree until the stretch is opened; `build_environment.py` builds the development stretch alone so far.
- DeltaRecon stays as it is. If its protocol or one of its commands does not fit a core, write that down as a finding for the DeltaRecon repository instead of bending the adapter around it.
- The default tests of an adapter run on a small history written for the tests. A test that needs the real clone carries the marker `real_core` and gets the clone through the fetch script.
- Work on adapters, walks and case lists belongs to step 2. Put `Step: 2` in the final paragraph
  with all other Git trailers, with no blank line between them. After committing, check that
  `git log -1 --format='%(trailers:key=Step,valueonly)'` prints `2`.
- The cut rule is committed and pushed before the first walk of any stretch, so that the public history shows that the boundaries stood before the result of any walk. An adjustment changes only a target length; it is a commit of its own that states its reason and the numbers seen, at most one per core and before step 7.
- The case lists of the held-back sets are written before step 7. The hash of each list is committed under `cases/`.
- Derive the list from one walk per declared stage on all model points, holding the inputs of
  state 0 of the stretch where the releases of the core name input data (`delib-testbed` names none).
  For each state omitted at either end, keep the failed run under
  `<stage>/did-not-run/<number>/` as described in the README. A shorter walk alone proves no failure.
- An answer selects elements by revision and ID. Taken together in revision order from the older
  end on the inputs of the walk, they must reproduce the newer end for the target quantity under
  the case tolerance at every model point and period, including unchanged, added and removed
  coordinates. No proper subset may do so. Every such selection is right, so the list holds no
  model answer. Check inclusion-minimality across the whole case. A change and its later reversal
  can cancel across revisions. Single omissions and group tests can disprove an answer, but
  confirmation requires ruling out every proper subset. An incomplete check leaves the answer
  unconfirmed. In DeltaRecon 0.3.0, `isolate` seeks within one revision a set that fails without any one
  of its elements and without any one of its groups, the elements over all files that share an
  identifier; it does not rule out every proper subset. The rule for a whole case is decided.
  `cases/check_selection.py` checks that a selection reproduces a case or a group, and
  `cases/shorten_selection.py` shortens all elements of a case to one that does and that no longer does without
  any one of its revisions, identifier groups, elements or sets of elements that change one identifier; the
  check that no proper
  subset does is still to be built, so nothing is confirmed yet. A run can take a selection over all revisions of a case, from the manifest
  of `elements --older --newer`; one rejected with `elements_not_applicable` does not reproduce it.
- The folder of the held-back sets is closed to the sessions that change the agent: such a session reads neither the case lists nor the walk folders, runs and transcripts in it. The held-back history is closed to it too: it reads no message and no diff of a revision in a measurement or acceptance stretch, neither in a clone nor on GitHub. So is the folder of the full clones, `../deltarecon-cores-clones`, apart from the full check of the cut rule. The clipped clones hold no held-back history and so guard against reading it by accident; the repositories of the cores are public, so this rule stays.
