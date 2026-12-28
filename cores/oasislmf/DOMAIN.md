# Domain references of the OasisLMF adapter

This text says what the results of `oasislmf_adapter.py` mean. The adapter declares nine stages.
Each stage `oasislmf_<topic>` names the domain reference `deltarecon-agent/oasislmf_<topic>`,
version 1. The sections up to "Environment" belong to the domain reference of every stage; the
section "Stages" holds what differs.

The core is `https://github.com/OasisLMF/OasisLMF`, a framework that runs catastrophe models. The
adapter uses one part of it, the exposure run: for a portfolio and one event that destroys a given
share of every insured value, it computes what the policies pay and what is left of that after
reinsurance. The stage lists are taken from the state
`75b1b6bc260c21056d6d03cd0f0b5a0bd34b711b`, the first state of the development stretch. This text
counts the states of the stretch from it: state 0 is the first one, state 100 the last.

Status: the maintainer decided the stages, the model point, the time basis, the quantities, that
nothing is a parameter, the files a call sees and the spelling of numbers on 2026-12-22. On
2026-12-23 the maintainer decided that `todo/big_reins` belongs to no stage and that a quantity
stays what the core gives, also where the core counts a loss several times (see "Stages and
quantities"), and confirmed the kinds of the table columns (see "Model point tables"). Everything
else was read from the code and the input files of the core, or measured by runs of its first and
its last state.

## Stages and quantities

At the first state the core ships its test cases as folders below `validation/`. A test folder
holds a small portfolio: `location.csv` with the insured locations, `account.csv` with the policies
of the accounts they belong to and, where there is reinsurance, `ri_info.csv` with the contracts
and `ri_scope.csv` with what each contract covers. The folder directly below `validation/` is the
topic of a test folder. Each topic is one stage; a topic whose folders differ in having
reinsurance is two, because only a folder with reinsurance has `loss_ri`.

257 folders of the first state hold both `location.csv` and `account.csv`:

- 235 belong to a stage. The lists are the same for every state.
- 12 repeat the input files of another folder, byte for byte: `reinsurance1/units/sc2` to
  `reinsurance1/units/sc13` those of `insurance_conditions/sc2` to `insurance_conditions/sc13`. A
  folder that stands twice counts once, here under `insurance_conditions`.
- 10 belong to no stage, because the core cannot compute them at the first state:

| Test folder | Reason |
|---|---|
| `insurance/units/fm50` | a condition of the account table is missing |
| `insurance_conditions/sc2` | numbers with thousands separators |
| `insurance_conditions/sc3` | numbers with thousands separators |
| `insurance_conditions/sc8` | numbers with thousands separators |
| `insurance_conditions/sc9` | numbers with thousands separators |
| `insurance_conditions/sc10` | a key error while the terms are built |
| `insurance_conditions/sc11` | a condition of the account table is missing |
| `insurance_conditions/sc12` | no calculation rule for the terms |
| `insurance_conditions/sc13` | no calculation rule for the terms |
| `todo/big_reins` | a write past the end of an array in the first reinsurance step |

On the same input files the last state of the stretch computes `todo/big_reins` and still fails on the
other nine.

The quantities have the names of the core:

| # | Name | Meaning |
|---|---|---|
| 1 | `loss_gul` | The loss of the location before any term of a policy. |
| 2 | `loss_il` | What the policies of the account pay of this loss, before reinsurance. |
| 3 | `loss_ri` | What is left of `loss_il` for the insurer after reinsurance: the net amount, not the ceded part. Only in a stage with reinsurance. |

A term that holds for a whole account or for a group of locations is applied to their losses
together. What the policy then pays is spread over the locations in proportion to their losses.

The core counts `loss_gul` once for every policy and layer of the account and once for every row
the location has in `location.csv`. With one policy layer and one row, as for 10,154 of the 11,486
model points of the first state, it is the insured value of the location times the loss factor.
For the others it is a whole multiple of that, up to 49 times in `insurance_conditions/sc1`.

`loss_il` and `loss_ri` are sums over the policies and layers of the account, and each of these counts
once. The rows of a location count there as well: every row brings the whole loss of the location
into the calculation, so a location with four rows enters a policy with four times its loss. This
holds for 128 model points, the locations with several rows in `insurance_conditions/sc1`, `sc4` and
`sc5` and in `issues/724`, and it moves the amounts of the locations that share terms with them. These
amounts are what the core computes, not what the policies would pay for the location once.

## Model point

A model point is one location of a test folder at one loss factor. Its id is
`<folder>/<portfolio>/<account>/<location>/<loss factor>`, for example
`insurance/units/Q1_all/Q1/58/115/1.0`: the path of the test folder below `validation/`, the
columns `PortNumber`, `AccNumber` and `LocNumber` as `location.csv` writes them, and the loss
factor.

The loss factor is the share of every insured value that the event destroys. Every folder is
computed at 1.0, a total loss, and at 0.1. At 1.0 the limit of a policy often hides what its
deductibles do. A folder that holds `loss_factors.csv` is computed at the factors this file names
as well; at the first state only `insurance/units/fm7` does, which adds 0.5.

The same location in two folders, or at two loss factors, is two model points. A location with
several rows in `location.csv`, such as one per condition, is one. At the first state the nine stages
hold 11,486 model points.

## Time basis

| Identifier | Period | Origin | Index |
|---|---|---|---|
| `single_event` | One event. | None. The event has no date. | Always 1. |

A model point has exactly one period. The core computes one event and no time. Two loss factors are
two events, so they make two model points and not two periods.

## Selection

1. The results of a model point do not depend on the selection. A run computes every test folder
   the selection touches as a whole, at the loss factors it needs; a subset run returns the values
   of a full run for the model points it names.
2. The values of a model point depend on the data of other rows of its test folder: on the other
   locations of its account and, through reinsurance, on the other accounts a contract covers. A
   change can move an amount from one location to another and leave the total of the account as it
   was.
3. A sum of `loss_il` or `loss_ri` over locations of one folder at one loss factor is an amount of
   money. A sum over folders or over loss factors is not: folders name different currencies and
   repeat each other's portfolios, and two loss factors are two events that exclude each other. A
   sum of `loss_gul` is an amount only where it counts every location once, see above.

## Units, levels and signs

Every quantity has the unit `currency of the folder`: an amount of money for one event, in the
currency the input files of the test folder name. No folder names two currencies. At the first
state they name CAD, USD, JPY, EUR or GBP; 12 folders name none, and 6 folders of `oasislmf_todo`
write `0` for the currency of a location or an account beside a contract in USD.

The level of every quantity is the location in one test folder at one loss factor.

A loss is positive. No amount is negative, `loss_il` is never above `loss_gul`, and `loss_ri` never
above `loss_il`: this holds for every model point at the first and at the last state.

## How a state is computed

The adapter calls the exposure run of the core (`OasisManager().run_exposure`) once per test folder
and loss factor and reads its output table, which has one row per location.

1. A call sees the five input files `location.csv`, `account.csv`, `ri_info.csv`, `ri_scope.csv` and
   `loss_factors.csv` of its folder and no other file of it. The expected values the core keeps
   beside them are never read.
2. The options are the same at every state: output per location, one loss factor, sorted output, no
   printed summary. Every other option keeps the default of the state.
3. The core computes in Python and through the compiled programs of its sister project, which it
   starts through the shell. Every state runs with the same programs, see "Environment".
4. A value is exported as the core writes it, without rounding.

One call per loss factor, and always the whole folder, because a value can hang on what else is in
the call: with several factors in one call the core computes reinsurance right for the first one
alone, and at the states 0 to 13 an output that meets the end of a buffer is written twice and
counts twice. Which output that is follows from the number and the order of the outputs in the
call.

A model point that fails is a finding. All model points of a call fail, with one message, when the
core raises an error, when one of its programs fails or reports a line it cannot read, when a
table lost rows on its way, or when the call does not end in 15 minutes. The core itself would
show a lost row as a loss of zero. A single model point fails when the output has no row or several
rows for its location, or a value that is no finite number.

Every compiled function checks the bounds of its arrays. Without this check a write past the end of
an array lands in memory that belongs to something else, and the result hangs on the machine.

## What a run cannot show

A revision can change the core without moving a value of any stage. Apart from changes that are
equal in effect, these are the reasons:

- **The version of the compiled programs.** The core names the version it wants in `setup.py`. It is
  3.5.1 at the first state and rises 14 times inside the stretch, first at state 23
  (`61b21e37a33a7074d3cc2b56802a8f38ce192618`). Every state runs with the programs of the published
  release 1.15.0, so a revision that only raises this version shows nothing.
- **A small change.** The programs write a loss of one coverage under one policy layer with two
  decimals, so a change below half a cent is lost. They also hold it as a 32-bit number, which
  has about seven digits: from 8,388,608 units on, a loss moves in steps of one unit or more.
  `loss_il` and `loss_ri` are sums of such losses.
- **Which file of a folder the core picks.** From state 70 on
  (`ec7c2a2c87bf06d5348600a730b1c662fdc9a64f`) the core takes a file whose name only begins as
  expected. At the first state `todo/fm24` holds a second file whose name begins with `ri_scope`. A
  call sees the input files alone, so neither the rule nor the second file moves a value.
- **Code the exposure run does not call:** the run of a catastrophe model with its lookup, its
  generation of losses and its reports, the command line, and the client of the platform.
- **The default of an option the call sets itself,** such as the sorting of the output.

## Classes of paths

There is no parameter. The terms of the policies and the reinsurance programme stand in the input
files and are `data`; the tables in `oasislmf/_data/` that lead from the terms to the calculation
rules are `code`. An insurer sets the terms and the programme, so by the rule of this repository
they would be parameters. For this core they belong to the test folder, as the insured locations
do, and they are held with them. A release identity names no `parameter_set`, and the parameter
inventory of a run is empty.

A revision is classed by the paths it touches. These are the paths that differ between the
revision and the commit before it on the first-parent line; a merge is compared with its first
parent. A deleted path counts, and a moved file counts with both of its paths.

| Path | Class |
|---|---|
| `oasislmf/**` ending in `.py`, `.json` or `.csv` | `code` |
| `validation/**/location.csv`, `account.csv`, `ri_info.csv`, `ri_scope.csv` and `loss_factors.csv`, outside a folder `expected/` or `runs/` | `data` |
| any other path | none |

The classes follow the paths. A class says what kind of file a revision touches, not that the
revision moves a value:

- A module the exposure run does not call counts as `code`.
- An expected value and `setup.py` have no class.
- An input file counts as `data` also when its folder belongs to no stage.

The classes belong to the repository, not to a stage: a revision that changes an input file of one
stage carries `data` in the history of every stage. What a revision changes for one stage the adapter
says apart: the classes of the paths the stage uses, which are the files of the class `code` and
the input files of its folders, each only when its content changes.

One revision fixes `code_state` and `input_data`. The adapter can hold `input_data`, the input files
of the stage, while revisions are applied: the code is then that of the last enabled revision, and
the input files are those of the release. DeltaRecon then names every revision that carries
`data` as not shown (`not_shown`): its change of input files is left out, while its change of code is
applied. Among them it names those that change an input file of the stage (`not_shown_for_stage`).

A revision can also be split into elements, each a hunk of a file it changes, or a whole file it
adds, deletes, or changes when the file is not UTF-8 before or after, and any subset of them
applied to the state before it. The revisions between two states can be split together, and a
selection of their elements applied to the older state; one that leaves out an earlier element a
later one was made on is rejected. The split is of a stage. It takes the files of the class `code` and
the input files of the folders of the stage; it leaves out the input files of other folders, every
path without a class, and a file whose content stays the same. An element of an input file
applies to the input files the run reads, which are those of the input data of the release.

## The inputs of later states

Inside the stretch the core moves, rewrites and deletes test folders. A commit that lacks a
required input file of a folder of the stage has no state of this stage: a result without these
model points would read as a loss of them.

| From state | Commit | Stages that lack folders from there on |
|---|---|---|
| 41 | `c8816f18e017b5377f26937909a5ae46ce521da3` | `oasislmf_insurance` (5 of 23), `oasislmf_insurance_step` (1 of 6), `oasislmf_reinsurance1` (97 of 156), `oasislmf_reinsurance1_direct` (1 of 1), `oasislmf_todo` (22 of 22) |
| 51 | `aa5e498feda9efba5c581626a9900f393009aa82` | `oasislmf_issues` (6 of 6), `oasislmf_issues_direct` (1 of 1) |

The other two stages have their folders at every state. The input files of
`oasislmf_insurance_conditions` never change; `location.csv` and `account.csv` of every folder of
`oasislmf_reinsurance2` are rewritten at state 41. Up to state 40 no input file of any stage changes.
So the later code of a stage is to be run on held input data, those of the first state:

- `regression` from a run of the first state holds its input data, and so do `walk`, `search` and
  `isolate` after it.
- `request` takes the input data of the state it names. In the stages of the table it is therefore
  rejected from the state given there on, with `unknown_reference` and the names of the first
  folders that lack a file. With `--input-data-from` and the record of a succeeded run on the inputs
  of the first state it takes these instead.
- A request for a subset of the elements of one revision names the state before the revision and
  needs the option as soon as that state is rejected.
- A selection of the elements between the first state and a later one runs on the first state and so
  on its inputs. The elements of the class `data` hold the deletions of the table: with one that
  deletes a required file the run ends with an error. All elements but those of this class give the
  later code on the inputs of the first state.

## Model point tables

DeltaRecon's commands `model-points` and `breakdown` read the model points of a state through the
adapter. Per stage the adapter gives a table `points` with one row per model point, and one table
per input file with every row of this file in every folder of the stage: `location`, `account` and, in
a stage with reinsurance, `ri_info` and `ri_scope`. They are read from the files the calls of the same
state see.

A row of a further table belongs to every model point that has its values in the key columns:

- `location` and `account` by the folder and the numbers of portfolio, account and location. A model
  point can have several rows there, such as one per condition of its location, or one per policy,
  layer, step or condition of its account.
- `ri_info` and `ri_scope` by the folder alone, so all model points of a folder have the same rows. In
  `ri_scope` an empty portfolio, account, policy or location stands for all of them, which no
  equality of keys expresses. These columns are therefore categories there.

In `points` the test folder stands twice, as the key `folder` and as the category `test_folder`, because
DeltaRecon takes no key for an attribute.

The kinds of the columns, confirmed by the maintainer:

| Table | Kind | Columns |
|---|---|---|
| `points` | `key` | `model_point_id`, `folder`, `PortNumber`, `AccNumber`, `LocNumber` |
| `points` | `category` | `test_folder` |
| `points` | `number` | `loss_factor` |
| `location` | `key` | `folder`, `PortNumber`, `AccNumber`, `LocNumber` |
| `location` | `category` | `CountryCode`, `PostalCode`, `GeogScheme1`, `GeogName1`, `GeogScheme2`, `GeogName2`, `OccupancyCode`, `ConstructionCode`, `LocCurrency`, `LocPerilsCovered`, `CondNumber`, `LocPeril`, `LocDedType1Building`, `LocDedType3Contents`, `LocDedType4BI`, `LocDedType5PD`, `LocDedType6All`, `LocLimitType6All`, `CorrelationGroup`, `LocName`, `AreaCode`, `CondPriority`, `LocGroup`, `IsTenant`, `BuildingID`, `StreetAddress`, `AreaName` |
| `location` | `number` | `Latitude`, `Longitude`, `NumberOfBuildings`, `BuildingTIV`, `OtherTIV`, `ContentsTIV`, `BITIV`, `LocDed1Building`, `LocDed2Other`, `LocDed3Contents`, `LocDed4BI`, `LocDed5PD`, `LocDed6All`, `LocMinDed6All`, `LocLimit1Building`, `LocLimit2Other`, `LocLimit3Contents`, `LocLimit4BI`, `LocLimit5PD`, `LocLimit6All`, `YearBuilt`, `NumberOfStoreys` |
| `account` | `key` | `folder`, `PortNumber`, `AccNumber` |
| `account` | `category` | `PolNumber`, `PolPerilsCovered`, `AccCurrency`, `LayerNumber`, `PolPeril`, `PolDedType6All`, `PolLimitType6All`, `AccPeril`, `CondPeril`, `CondName`, `CondNumber`, `CondPriority`, `CondLimitType6All`, `StepFunctionName`, `StepTriggerType`, `StepNumber`, `PayOutType`, `TriggerType` |
| `account` | `number` | `LayerParticipation`, `LayerLimit`, `LayerAttachment`, `PolDed6All`, `PolMinDed6All`, `PolMaxDed6All`, `PolLimit6All`, `AccLimit6All`, `CondDed6All`, `CondMinDed6All`, `CondLimit6All`, `DeductibleBuilding`, `TriggerBuildingStart`, `TriggerBuildingEnd`, `PayOutBuildingStart`, `PayOutLimitBuilding`, `TriggerContentsStart`, `TriggerContentsEnd`, `PayOutContentsStart`, `PayOutLimitContents`, `TriggerBuildingContentsStart`, `TriggerBuildingContentsEnd`, `PayOutBuildingContentsStart`, `PayOutLimitBuildingContents`, `ExtraExpenseFactor`, `ExtraExpenseLimit`, `DebrisRemovalFactor` |
| `ri_info` | `key` | `folder` |
| `ri_info` | `category` | `ReinsNumber`, `ReinsLayerNumber`, `ReinsName`, `ReinsPeril`, `ReinsPerilCode`, `ReinsCurrency`, `InuringPriority`, `ReinsType`, `AttachmentBasis`, `ReinsInceptionDate`, `ReinsExpiryDate`, `UseReinsDates` |
| `ri_info` | `number` | `CededPercent`, `RiskLimit`, `RiskAttachment`, `OccLimit`, `OccAttachment`, `PlacedPercent`, `ReinstatementNumber`, `ReinsPremium`, `DeemedPercentPlaced`, `ReinsFXrate`, `TreatyShare` |
| `ri_scope` | `key` | `folder` |
| `ri_scope` | `category` | `ReinsNumber`, `PortNumber`, `AccNumber`, `PolNumber`, `LocNumber`, `RiskLevel` |
| `ri_scope` | `number` | `CededPercent` |

How the kinds were chosen: a key names the model point of a row. A code, a name, a flag, a rank and a
date is a category, also where the file writes it as a whole number, as `OccupancyCode`, `LayerNumber` or
`InuringPriority`. An amount, a share, a count, a coordinate and a year is a number. The two dates
of a contract are categories because the files write them as `31/12/2018`, which is no date in the
form DeltaRecon reads.

The tables give 129 columns of the files, all that hold more than `0` in some folder of the stages at
the first state, except the 11 below. Further 335 columns of the files hold nothing but `0` in any
of these folders and are not given.

| Table | Left out |
|---|---|
| `location` | `FlexiLocUnit`, `FlexiLocTestCase`, `FlexiLocPolNumber`, `FlexiLoc_TestCase`, `FlexiLoc_ExpectedGrossLossDR100`, `FlexiLoc_ExpectedNetLossDR100`, and a column without a name |
| `account` | `FlexiAccUnit`, `FlexiAccTestCase`, `FlexiAcc_TestCase`, `FlexiLoc_TestCase` |

These are the free fields of the format. They hold labels of the tests and expected losses, and an
expected value is never given.

A value is the text of the file, with one exception. In a column of the kind `number` blanks around
a number are dropped, and a number that begins with its point is given the zero before it: `0 `
becomes `0`, and `.50` becomes `0.50`. The value stays the same. DeltaRecon refuses both spellings,
and at the first state 13,061 of the 118,565 filled number cells have one of them, in 167 folders of
four stages. Nothing else is rewritten, so any other odd spelling and any text that is no number,
such as a field of blanks, reach DeltaRecon as they stand and are refused there. This differs from
the rule for GETTSIM, whose tables give every text as it stands.

An empty field is the missing value; no other text is taken for one. A line without any value is no
row. A name the header holds twice names its first column. A column a file lacks is empty.

## Environment

The core runs in worker processes in a pinned environment, `environments/oasislmf-development`:
Python 3.8.20 and the libraries of the cut-off date 2021-02-27, the day after the first state
(`environment/development.in`), and beside them the compiled programs of the published wheel of
release 1.15.0 of the core, taken by its hash. The wheel gives nothing but the programs. The
environment runs on Linux on x86-64 alone.

A release identity names the environment in its `engine_version` reference: the version of the
adapter, the versions of Python, numpy, pandas, numba, llvmlite and numexpr, and the first 12
digits of the SHA-256 of the lock (`environment/development.lock`) and of the wheel. An environment
built from another lock therefore has another identity, also when these versions stay the same. A
run whose worker imports other versions ends with an error.

A result depends on the state of the code, the input data and this environment alone. The worker gets
a fixed list of variables and none of the caller's; the functions the core compiles while it runs are
compiled for any x86-64 processor, not for the one at hand; each call computes in one thread and in
a folder of its own; and of the programs of the machine the shell alone takes part. The number of
calls at a time, `--workers`, changes no value.

## Stages

"Folders", "Locations" and "Model points" are those of the first state. The quantities stand in
export order.

### `deltarecon-agent/oasislmf_insurance`, version 1

Direct insurance: deductibles and limits per location, per coverage and per policy, shares and
layers, and in some folders conditions for a group of locations. Folders: 23. Locations: 1,276.
Model points: 2,554, because `insurance/units/fm7` is computed at 0.5 as well. Quantities:
`loss_gul`, `loss_il`.

The test folders are `insurance` and, below `insurance/units/`, `Q1_all`, `Q2_all`, `Q3_all`,
`Q4_56`, `Q4_all`, `fm11`, `fm12`, `fm13`, `fm14`, `fm15`, `fm17`, `fm18`, `fm19`, `fm3`, `fm4`, `fm40`,
`fm41`, `fm5`, `fm6`, `fm7`, `fm8`, `fm9`.

### `deltarecon-agent/oasislmf_insurance_conditions`, version 1

Direct insurance with special conditions: in every folder the account names conditions, each for a
group of its locations. In `sc6` and `sc7` the one condition has neither a deductible nor a limit. In
the other three a location stands under several conditions at once, with one row for each, and
counts once per row, see "Stages and quantities".
Folders: 5. Locations: 540. Model points: 1,080. Quantities: `loss_gul`, `loss_il`.

The test folders are, below `insurance_conditions/`, `sc1`, `sc4`, `sc5`, `sc6`, `sc7`.

### `deltarecon-agent/oasislmf_insurance_step`, version 1

Step policies: what a policy pays goes by steps of the damage, one row of `account.csv` per step.
Folders: 6. Locations: 208. Model points: 416. Quantities: `loss_gul`, `loss_il`.

The test folders are `insurance_step` and, below `insurance_step/units/`, `fm54`, `fm55`, `fm57`,
`fm58`, `fm59`.

### `deltarecon-agent/oasislmf_issues`, version 1

Cases with reinsurance that the core keeps under the number of an issue, each with one to three
contracts. In `issues/724` two locations stand twice and count twice, see "Stages and quantities".
Folders: 6. Locations: 148. Model points: 296. Quantities: `loss_gul`, `loss_il`,
`loss_ri`.

The test folders are, below `issues/`, `721`, `721_0`, `724`, `724_0`, `751`, `751_0`.

### `deltarecon-agent/oasislmf_issues_direct`, version 1

The one case of the same topic without reinsurance: an account with two layers. Folders: 1.
Locations: 10. Model points: 20. Quantities: `loss_gul`, `loss_il`.

The test folder is `issues/710`.

### `deltarecon-agent/oasislmf_reinsurance1`, version 1

Reinsurance where every contract has the same inuring priority: none works on what another one
leaves. Folders: 156. Locations: 1,036. Model points: 2,072. Quantities: `loss_gul`, `loss_il`,
`loss_ri`.

The test folders are `reinsurance1`, `reinsurance1/issue` and 154 folders below `reinsurance1/units/`.
The first two letters of the latter name their kind of contract; the folder `reinsurance1` holds
all five kinds, `reinsurance1/issue` contracts of the kind `CXL`.

| Folders | Number | `ReinsType` | Kind of contract |
|---|---|---|---|
| `CX…` | 37 | `CXL` | excess of loss for a catastrophe |
| `FA…` | 25 | `FAC` | facultative |
| `PR…` | 52 | `PR` | excess of loss per risk |
| `QS…` | 28 | `QS` | quota share |
| `SS…` | 12 | `SS` | surplus share |

### `deltarecon-agent/oasislmf_reinsurance1_direct`, version 1

The one folder of the same topic without reinsurance. Folders: 1. Locations: 2. Model points: 4.
Quantities: `loss_gul`, `loss_il`.

The test folder is `reinsurance1/units/SS01_0`.

### `deltarecon-agent/oasislmf_reinsurance2`, version 1

Reinsurance with two to four inuring priorities: the core computes them in order, and a contract
of a later one works on what the earlier ones leave. Folders: 15. Locations: 2,298. Model points:
4,596. Quantities: `loss_gul`, `loss_il`, `loss_ri`.

The test folders are `reinsurance2` and, below `reinsurance2/units/`, `xx32`, `xx38`, `xx39`, `xx42`,
`xx43`, `xx45_A`, `xx45_L`, `xx45_P`, `xx47`, `xx53`, `xxAcc1`, `xxAcc2`, `xxAcc3`, `xxAcc4`.

### `deltarecon-agent/oasislmf_todo`, version 1

Cases with reinsurance that the core keeps under `todo`, of all five kinds of contract, most of them
with a single inuring priority. Folders: 22. Locations: 224. Model points: 448. Quantities:
`loss_gul`, `loss_il`, `loss_ri`.

The test folders are, below `todo/`, `FA45_149`, `FA45_150`, `FA45_151`, `FA45_152`, `QS05`, `QS46_1`,
`QS46_x6`, `QS47_x2`, `fm24`, `fm27`, `piwind10`, `ri_multiple_cxl_at_different_inuring_levels`,
`ri_multiple_cxl_at_same_inuring_level`, `ri_multiple_facs_same_inuring_level`, `ri_single_QS`,
`ri_single_QS_with_location_level_risk_limits`, `ri_single_cxl`, `ri_single_loc_level_PR_all_risks`,
`ri_single_loc_level_PR_loc_filter`, `ri_single_loc_level_fac`, `ri_single_pol_level_fac`,
`ri_single_pol_level_fac_with_direct_layers`.
