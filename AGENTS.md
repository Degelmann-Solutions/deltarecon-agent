<!-- bmad:context -->
<!-- Verified 2026-12-09 against 735ccde. Managed by bmad-project-context; edits inside this block are replaced on refresh. Keep anything you want preserved outside the markers. -->

## deltarecon-agent

An agent that explains release deviations: given two results of a Life valuation chain, it names the change inside a revision that causes each deviation, using deterministic commands of DeltaRecon (`Degelmann-Solutions/deltarecon`) for every search step. Python, uv. Open source (Apache-2.0); the build plan is private and not part of this repository.

## Policy

- Write everything in the repository in English: code, comments, docs, commit messages. The conversation may be German; it never changes the language of artifacts.
- This repository is public. Never name insurers, vendors, clients, or anything from client work; never commit BMad files, planning output, or `.input/` material. Summarize planning decisions in English; never copy them verbatim.
- Never commit files or diff hunks of an analysed repository, whatever its licence. Reference them by repository URL and commit hash, and fetch them by script into `/repositories/`.
- Never push to `main`; every change goes through a pull request.
- Steps that act outside the working tree (pushing, opening PRs, creating repositories, changing visibility, publishing) run only in the main session and only after the maintainer says go. A delegated agent never runs them.
- Model runs (episodes, measurement runs) are free to start while they are billed through the subscription. Ask before any run billed per token through an API key.
- Changes to the step command or the apply-subset command go into the DeltaRecon repository, never into a copy here.

## Running and verifying

- TODO: no `pyproject.toml` yet. Decided stack: Python `==3.14.9` with uv, as in DeltaRecon. Run tools through `uv run`, never a bare `python` or `pytest`.
- Run the full test suite for code changes. A commit that only touches docs or data does not need it.
- After any amend, rebase, or squash of a commit that will be pushed, run the full test suite again on the result before the push.

## Conventions that differ from defaults

- Add a trailer `Step: N` when a commit advances a step of the build process. N is the step number from 1 to 15; ask the maintainer if unsure. Other commits carry no trailer.
- The agent only reads. It selects from the existing diff hunks of a revision and never writes or edits code under analysis.
- The program decides whether an explanation is complete, never the agent or another model. A selection holds when it alone reproduces the revision's full deviation and dropping any single selected element no longer does (1-minimality).
- Commands address elements by ID only ("apply these IDs"), never by hunk text, so that a syntactic mode can be added later without a rebuild.
- When contract text, README, or a comment describes behaviour, change it in the same commit as the code and check it against the code.

## Known pitfalls

- Never overwrite a pinned expected value to make a test pass.
- Use actuarial terms only for actuarial objects. Never call a result change a premium contribution ("Beitrag"). Say "change analysis" ("Veränderungsanalyse"), never "movement analysis". Use DeltaRecon's own term "library", never "engine".
- Actuarial semantics are confirmed with the maintainer before the build, never inferred. This covers the time basis (one projection time for all model points, starting at the valuation date), quantity names, and what counts as a parameter: whatever an insurer sets is a parameter, even when it sits in code.
- Never assume a lab setting. In practice, two results come first, often only aggregated. Many changes are intended, there is no reference, and every input may change between runs.
- Make the test bed harder only by making it more realistic, never by withholding what the agent would have in a real development environment (file names, line counts, commit messages).
- Before stating what DeltaRecon or a model does, read the code. A claim without that check has been wrong before.

<!-- /bmad:context -->
