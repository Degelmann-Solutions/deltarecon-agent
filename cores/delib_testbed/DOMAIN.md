# Domain references of the delib-testbed adapter

This text says what the results of `delib_testbed_adapter.py` mean. The adapter declares ten stages.
Each stage `testbed_<product>` names the domain reference `deltarecon-agent/testbed_<product>`,
version 1. The sections up to "Environment" belong to the domain reference of every stage; the
section "Stages" holds what differs.

The core is `https://github.com/Degelmann-Solutions/delib-testbed`, projection models of ten German life
insurance products for modelx, built from the library lifelib. The development stretch goes from the
state `3efd34e37467ee6fcbce5094d8d8e6e6ad91d8f3` to `6c6596c3dfcacf3904ab92d40533413778f33424`. This text
counts its states from the first one: state 0 to state 148.

Status: the maintainer decided the stages, the rule for the model points that fail, the time basis, the
quantities, what counts as a parameter, and that the stock is published on 2026-12-28, and confirmed the
kinds of the columns with this text on 2026-12-29 (see "Model point table"). Everything else was read from
the code and the documents of the core, or measured by runs of its states.

## Stages and quantities

A stage is one product. The core computes each product by a model of its own, on cells that all products
share. The quantities are the columns of the monthly statement of the model, `result_cf`, under the names
and in the order of the core. One column is left out: `liability_cf` is `net_cf` with the opposite sign in
every product, so it would double every deviation of `net_cf`.

Each product has quantities that are 0 for every model point in every month, because the rules that fill
them come later in the history. They stay in the stage. "Stages" names those that are 0 at both ends of
the stretch.

| Name | Unit | Meaning |
|---|---|---|
| `pols_if` | policies | The policies in force at the start of the month. Month 0 has the count of the model point, its column `pols_if_init`. For `sofortrente` the share for which a payment is still owed. |
| `pols_annuity` | policies | The policies the annuity is paid on in the month. |
| `pols_paying` | policies | The policies that pay premiums at the start of the month. |
| `pols_annuity_pay` | policies | The policies a monthly annuity instalment is paid on in the month. |
| `pols_actv` | policies | The active lives at the start of the month. |
| `pols_dis` | policies | The lives that receive the disability benefit at the start of the month. |
| `pols_runoff` | policies | The lives in the run-off period after a benefit has ended (§ 174 VVG) at the start of the month. |
| `pols_prem` | policies | The policies that pay premiums at the start of the month. |
| `pols_act` | policies | The active lives at the start of the month. |
| `pols_care` | policies | The lives in need of care at the start of the month, in the waiting period or in payment. |
| `pols_paid_up` | policies | The paid-up policies. |
| `pols_pending` | policies | The lives whose claim is reported and not yet decided. |
| `premiums` | EUR | The premiums received at the start of the month. |
| `premiums_topup` | EUR | The additional payments received beside the regular premiums. |
| `prem_waived` | EUR | The premiums waived, a memo item. |
| `prem_deferred_cf` | EUR | The premiums deferred and paid back. |
| `prem_guaranteed` | EUR | The guaranteed gross premium beside the one that is billed. |
| `prem_refund` | EUR | The premiums refunded after a claim was accepted. |
| `zulagen` | EUR | The state allowances received, once a year. |
| `zulagen_reclaimed` | EUR | The state allowances the allowance office claims back. |
| `subsidy_withheld` | EUR | The allowances withheld from a payout and passed on to the allowance office. |
| `claims_death` | EUR | The benefits on death. |
| `claims_maturity` | EUR | The benefits at maturity. |
| `claims_lapse` | EUR | The surrender values paid. |
| `claims_surrender` | EUR | The small surrender value where the minimum sum of a paid-up policy is missed. |
| `claims_transfer` | EUR | The capital that leaves by a transfer to another provider. |
| `claims_lumpsum` | EUR | The lump sums paid at the start of the annuity. |
| `claims_commutation` | EUR | The commutations, of a small annuity or after a death. |
| `claims_annuity` | EUR | The annuity payments. |
| `annuity_payments` | EUR | The annuity payments. |
| `annuity_guar` | EUR | The guaranteed part of the annuity payments. |
| `claims_annuity_bonus` | EUR | The part of the annuity or benefit paid from surplus. |
| `claims_guarantee` | EUR | The payments of the guarantee period after a death. |
| `claims_survivor` | EUR | The benefits to survivors. |
| `claims_refund` | EUR | The premium refunded on death. |
| `claims_partial` | EUR | The partial payouts. |
| `claims_rider` | EUR | The benefits of the riders. |
| `claims_advance` | EUR | The death benefit paid in advance and partial benefits, such as on a terminal illness. |
| `claims_va` | EUR | The capital that leaves by a pension sharing on divorce. |
| `claims_bu_rente` | EUR | The disability annuities paid. |
| `claims_reintegration` | EUR | The aid paid on a return to work. |
| `claims_lump_sum` | EUR | The one-off benefits. |
| `claims_au` | EUR | The benefits on a certified inability to work. |
| `claims_ci` | EUR | The benefits on a critical illness. |
| `claims_care` | EUR | The care benefits. |
| `claims_assist` | EUR | The one-off aids for a reorganisation or a rehabilitation. |
| `surplus_death_bonus` | EUR | The death bonus paid from surplus. |
| `surplus_payout` | EUR | The surplus paid out. |
| `surplus_credit` | EUR | The surplus credited to the account. |
| `payments_suspended` | EUR | The annuity payments withheld until a proof of life arrives. |
| `recoveries` | EUR | The annuities claimed back after a late notice of death. |
| `transfer_in` | EUR | The capital received from another provider. |
| `transfer_out` | EUR | The capital paid out by a transfer or by a pension sharing on divorce. |
| `fees_event` | EUR | The fees charged per event. |
| `expenses` | EUR | The insurer's own expenses, without commissions. |
| `claim_expenses` | EUR | The expenses of handling claims. |
| `commissions` | EUR | The commissions. |
| `net_cf` | EUR | The net liability cash flow, income positive. For `fondsgebundene_rentenversicherung` that of the insurer beside the unit fund. |
| `loan_cf` | EUR | The cash flow of the policy loan, income positive. |
| `garantieluecke_cf` | EUR | The amount the provider adds where the capital lies below the guaranteed premiums at the start of the annuity. |
| `kickback_cf` | EUR | The refunds of the fund companies. |
| `res_tariff` | EUR | The policy reserve on the bases of the tariff. |
| `zzr` | EUR | The additional interest reserve (Zinszusatzreserve). |
| `res_guar` | EUR | The value of the guarantee at maturity. |
| `res_claim` | EUR | The reserve of the benefits in payment. |
| `res_active` | EUR | The reserve of the active lives. |
| `bwr_alloc` | EUR | The valuation reserves allocated to the policy. |
| `prem_to_av` | EUR | The part of the premium that is credited to the unit fund. |
| `charge_acq` | EUR | The acquisition charges taken. |
| `charge_admin_prem` | EUR | The administration charges taken on the premium. |
| `charge_admin_fund` | EUR | The administration charges taken on the capital. |
| `charge_policy_fee` | EUR | The policy fees taken. |
| `charge_risk` | EUR | The risk charges taken. |
| `stornoabzug` | EUR | The surrender charges kept. |
| `withdrawals` | EUR | The partial withdrawals paid. |
| `av_releases` | EUR | The fund value released from the unit fund. |
| `death_strain` | EUR | The insurer's own cost of the death benefit. |
| `av_conv` | EUR | The conventional pot of the account. |
| `av_guard` | EUR | The pot of the account in the protected fund. |
| `guar_value` | EUR | The level of the guarantee. |
| `guar_shortfall` | EUR | The amount by which the account lies below the value of the guarantee. |
| `guarantee_fee` | EUR | The guarantee fee charged. |
| `annuity_guar_pp` | EUR per policy | The annuity per policy by the guaranteed annuity factor. |
| `annuity_curr_pp` | EUR per policy | The annuity per policy by the current annuity factor. |

## Model point

A model point is one contract, or a group of like contracts, of the stock in `points/`. Its id is the
`point_id` of the stock. The core ships a few dozen model points per product of its own; they are never
read.

The stock holds 2,000 model points per product. A generator drew them from the columns the core declares
and the values it allows; no row is a real contract. The same stock is computed at every state, so
between two states only the code and the tables of the core differ.

The stock was drawn from a later state than those of the development stretch. Some model points therefore
carry a value an earlier state refuses or has no rule for, and the core raises an error for them. A run in
which one model point fails has no result in DeltaRecon. So a stage computes the model points that run at
every state of the stretch at which the model can be read:

| Product | Model points | Left out | Failing at a state |
|---|---|---|---|
| `kapitallebensversicherung` | 1,643 | 357 | 153 to 322 |
| `risikolebensversicherung` | 1,919 | 81 | 77 to 81 |
| `klassische_rentenversicherung` | 1,918 | 82 | 82 |
| `basisrente` | 2,000 | 0 | 0 |
| `riester_rente` | 1,889 | 111 | 111 |
| `fondsgebundene_rentenversicherung` | 2,000 | 0 | 0 |
| `indexpolice` | 1,819 | 181 | 181 |
| `sofortrente` | 1,837 | 163 | 163 |
| `berufsunfaehigkeit` | 2,000 | 0 | 0 |
| `pflegerentenversicherung` | 2,000 | 0 | 0 |
| together | 19,025 | 975 | |

`points/development.json` lists every model point left out with the first state at which it fails, the number
of states at which it fails, and the message of the core. That a contract cannot be computed is a finding
about that state, so read this file beside the results: no walk over the stretch shows it. A contract that
has no month left to project counts as one that fails.

`find_points.py` wrote the list before any walk, from runs that kept nothing but the failures. The rule is
the same for every stretch. Each stretch has a list of its own, so a stage can have other model points in
another stretch. The model points are part of the release identity, see "Release identity".

## Time basis

| Identifier | Period | Origin | Index |
|---|---|---|---|
| `projection_month` | One month. | The first month the core computes for the model point. This is the valuation month, with one exception in `kapitallebensversicherung`, see below. | 0, 1, 2, … without a gap. |

The core counts months with a clock of its own, `t`. In seven products `t` counts from the start of the
contract, in three from the valuation date ("Stages" says which). The adapter does not export `t`: month 0
is the first row of the statement in every product.

In `kapitallebensversicherung` a state can move the first and the last month of a contract. The stock holds
46 contracts of this product that are within a policy year at the valuation date, and 27 whose term is no
whole number of years; the other products have neither, or count from the valuation date.

- State 0 opens a contract within a policy year at the start of that year, the last state at the valuation
  month. `d71b6f35a2a4f1ae52cd0d9f63f3eae178788e3a` changes it. For these contracts month 0 is another month
  of the contract before and after, and the later states have fewer months. Such a revision moves many
  quantities of these contracts at once. That deviation is real: the state takes another month for the
  first one.
- State 0 ends a contract at its last whole policy year, the last state in the month its term ends.
  `c6a3122af5ece77a8815e303d4620abb9cee32b7` changes it. The later states have more months.

A comparison names the months one side lacks as added or removed.

## Selection

1. The results of a model point do not depend on the selection, nor on the number of processes. The core
   gets the whole table of the stage, whatever is selected.
2. A sum over the model points of a stage is an amount of the group of contracts it stands for, see "Units,
   levels and signs". A sum over stages adds products of different kinds and has no meaning for the stock.

## Units, levels and signs

- `policies`: a number of contracts. Month 0 starts with the column `pols_if_init` of the model point, between
  0.01 and 100, and the count falls with the decrements.
- `EUR`: an amount in the month, or a level at the month for the reserves and the account values, for all
  contracts in force of the model point.
- `EUR per policy`: an amount for one contract.

No cash flow is discounted. `net_cf` and `loan_cf` are positive for income of the insurer. The other amounts
are positive for what their name says: a premium is income; a benefit, an expense and a commission are
outgo. Some are negative for a few model points, and the core computes them so: benefits in `basisrente` and
`klassische_rentenversicherung`, and `res_tariff` and `zzr` in `kapitallebensversicherung` and
`risikolebensversicherung` at the last state.

A value is what the core computes, as a 64-bit number and without rounding.

## How a state is computed

The adapter restores the shared core and the product, writes the model points of the stage as the model
point table, reads the model with modelx, exports it as plain Python and reads the statement of each model
point, `Projection[point_id].result_cf()`.

1. The model point table has the columns the schema of the state declares. A column the schema does not know
   is left out, because the core refuses a table with a column more. In the development stretch this is
   one column of `fondsgebundene_rentenversicherung`. A column the schema declares and the stock lacks ends the
   run with an error.
2. The program that runs a state is that of the adapter and the same for every state. The runner the core
   ships, `tools/run_baseline.py`, is not used, and a change of it shows nothing.
3. The checks a model holds of its own results are not evaluated. For some contracts of `sofortrente` a check
   is false at both ends of the stretch; their values are exported all the same.

A model point fails when the core raises an error, when a quantity is missing from the statement, when the
statement has no month or a gap between its months, and when a value is no finite number. Cells that call
each other in a circle end at 10,000 calls and fail the model point.

## Classes of paths

| Path | Class |
|---|---|
| `core/Core/**` and `products/<product>/<model>/**` ending in `.py` or `.json` | `code` |
| `schema_*.csv` in `core/Core/Data/` and in `products/<product>/` | `code` |
| any other `.csv` in these two places, but for `model_point_table.csv` | `parameter` |
| any other path | none |

The classes follow the paths:

- Every table a run reads is `parameter`, also where its values are set by law, as in `param_core.csv`.
- A value an insurer sets that stands in a formula counts as `code`. This differs from the rule of this
  repository, by which whatever an insurer sets is a parameter.
- The schema files say which columns and values a model point may have. They are `code`.
- The model point table the core ships, the documents, the tests and the tools have no class.

A revision of the shared core is used by all ten stages, one of a product by its own stage alone. So one
revision can be a change of ten products. What a revision changes for one stage the adapter says apart from
its classes.

A revision can also be split into elements, each a hunk of a file it changes, or a whole file it adds or
deletes, and any subset of them applied to the state before it. The revisions between two states can be
split together. The split is of a stage: it takes the files of the shared core and of the product that have
a class.

## Parameters

The parameter inventory of a run holds the tables of the class `parameter` the stage reads, one keyed table
per file under its path. The key of a table is the shortest run of columns from the left that tells its rows
apart. The columns `basis` and `provenance` say in words where a value comes from; they are left out.

## Release identity

A release is named by `code_state` and `parameter_set`, both the state commit, and by `engine_version`: the
adapter, the versions of the environment, the digest of its lock, and the digest of the model points. There
is no `input_data`, because no revision of the core holds the model points of a run. A run on other model
points, such as those of another stretch, has another `engine_version` and is no state of the same history.
A walk holds nothing, and it needs nothing to be held.

## Model point table

DeltaRecon's commands `model-points` and `breakdown` read the model points through the adapter: one table,
`points`, with a row per model point of the stage and the columns the schema of the state declares. A column
the state does not know is not shown. The commands need the environment with the model points the release
names.

The kinds of the columns, confirmed by the maintainer:

- `key`: `point_id`, `policy_id`, `contract_id`, `host_policy_id`.
- `date`: `issue_date`.
- `number`: an amount, a rate, a share, an age, a year, a month and a count. `NUMBERS` in
  `delib_testbed_stages.py` lists them.
- `category`: every other column, that is a value of a list, the name of a table or a scenario, a tariff
  generation, and a column that is 0 or 1 alone.

The core describes every column in its files `schema_columns.csv`, with a type. The kinds follow from it: a
number is a `number`, a value of a list a `category`, also where the list holds numbers, and a whole number a
`category` where it can only be 0 or 1. The keys and the date are texts there.

## Environment

The core runs in worker processes in a pinned environment, `environments/delib-testbed-development`:
Python 3.12.13 and the libraries the lock of the core names (`environment/development.in`), which does not
change in the stretch. The environment also holds the model points of the stretch. `build_environment.py`
builds it; its descriptor names both digests.

## Stages

The number of model points is that of the development stretch.

### `deltarecon-agent/testbed_kapitallebensversicherung`, version 1

Endowment insurance, the model `products/kapitallebensversicherung/KLV_DE_S`. Model points: 1,643.
The clock of the core counts from issue.

Quantities: `pols_if`, `premiums`, `claims_death`, `claims_maturity`, `claims_lapse`, `expenses`,
`commissions`, `net_cf`, `res_tariff`, `zzr`, `claims_partial`, `claims_rider`, `loan_cf`.

0 at both ends of the stretch: `claims_partial`, `claims_rider`.

### `deltarecon-agent/testbed_risikolebensversicherung`, version 1

Term insurance, the model `products/risikolebensversicherung/RLV_DE_S`. Model points: 1,919. The
clock of the core counts from issue.

Quantities: `pols_if`, `premiums`, `claims_death`, `claims_lapse`, `claims_maturity`, `expenses`,
`commissions`, `net_cf`, `res_tariff`, `zzr`, `claims_rider`, `prem_deferred_cf`, `claims_advance`,
`claims_surrender`, `prem_guaranteed`, `surplus_death_bonus`.

0 at both ends of the stretch: `claims_lapse`, `claims_maturity`, `claims_rider`,
`prem_deferred_cf`, `claims_advance`, `claims_surrender`, `prem_guaranteed`, `surplus_death_bonus`.

### `deltarecon-agent/testbed_klassische_rentenversicherung`, version 1

Deferred annuity with a guaranteed interest rate, the model
`products/klassische_rentenversicherung/RV_DE_S`. Model points: 1,918. The clock of the core counts
from issue.

Quantities: `pols_if`, `pols_annuity`, `premiums`, `claims_death`, `claims_lapse`,
`claims_commutation`, `annuity_payments`, `expenses`, `net_cf`, `res_tariff`, `zzr`,
`claims_partial`, `claims_rider`, `loan_cf`, `claims_annuity_bonus`, `claims_guarantee`,
`claims_survivor`, `bwr_alloc`, `annuity_guar`.

0 at both ends of the stretch: `res_tariff`, `zzr`, `claims_partial`, `claims_rider`, `loan_cf`,
`claims_annuity_bonus`, `claims_guarantee`, `claims_survivor`, `bwr_alloc`, `annuity_guar`.

### `deltarecon-agent/testbed_basisrente`, version 1

Subsidised annuity of the first layer (Basisrente), the model `products/basisrente/Basis_DE_S`.
Model points: 2,000. The clock of the core counts from the valuation date.

Quantities: `pols_if`, `pols_paying`, `premiums`, `claims_death`, `claims_annuity`,
`claims_survivor`, `expenses`, `commissions`, `net_cf`, `res_tariff`, `zzr`, `claims_rider`,
`claims_commutation`, `transfer_in`, `transfer_out`, `fees_event`, `premiums_topup`.

0 at both ends of the stretch: `res_tariff`, `zzr`, `claims_rider`, `claims_commutation`,
`transfer_in`, `transfer_out`, `fees_event`, `premiums_topup`.

### `deltarecon-agent/testbed_riester_rente`, version 1

Subsidised annuity with state allowances (Riester), the model `products/riester_rente/Riester_DE_S`.
Model points: 1,889. The clock of the core counts from the valuation date.

Quantities: `pols_if`, `pols_annuity_pay`, `premiums`, `zulagen`, `claims_death`, `claims_lapse`,
`claims_transfer`, `claims_lumpsum`, `claims_commutation`, `claims_annuity`, `expenses`,
`commissions`, `net_cf`, `res_tariff`, `zzr`, `claims_partial`, `claims_rider`,
`claims_annuity_bonus`, `claims_survivor`, `transfer_in`, `claims_va`, `zulagen_reclaimed`,
`subsidy_withheld`, `garantieluecke_cf`.

0 at both ends of the stretch: `res_tariff`, `zzr`, `claims_partial`, `claims_rider`,
`claims_annuity_bonus`, `claims_survivor`, `transfer_in`, `claims_va`, `zulagen_reclaimed`,
`subsidy_withheld`, `garantieluecke_cf`.

### `deltarecon-agent/testbed_fondsgebundene_rentenversicherung`, version 1

Unit-linked deferred annuity, the model `products/fondsgebundene_rentenversicherung/FRV_DE_S`. Model
points: 2,000. The clock of the core counts from issue.

Quantities: `pols_if`, `premiums`, `prem_to_av`, `charge_acq`, `charge_admin_prem`,
`charge_admin_fund`, `charge_policy_fee`, `charge_risk`, `stornoabzug`, `withdrawals`,
`claims_death`, `claims_lapse`, `claims_maturity`, `av_releases`, `death_strain`, `expenses`,
`commissions`, `net_cf`, `res_tariff`, `zzr`, `claims_rider`, `claims_annuity`, `fees_event`,
`av_conv`, `av_guard`, `guar_value`, `guar_shortfall`, `surplus_credit`, `kickback_cf`,
`guarantee_fee`, `annuity_guar_pp`, `annuity_curr_pp`.

0 at both ends of the stretch: `res_tariff`, `zzr`, `claims_rider`, `claims_annuity`, `fees_event`,
`av_conv`, `av_guard`, `guar_value`, `guar_shortfall`, `surplus_credit`, `kickback_cf`,
`guarantee_fee`, `annuity_guar_pp`, `annuity_curr_pp`.

### `deltarecon-agent/testbed_indexpolice`, version 1

Deferred annuity with an index option, the model `products/indexpolice/Index_DE_S`. Model points:
1,819. The clock of the core counts from issue.

Quantities: `pols_if`, `premiums`, `claims_death`, `claims_lapse`, `claims_maturity`, `expenses`,
`net_cf`, `res_tariff`, `zzr`, `claims_partial`, `claims_rider`, `loan_cf`, `claims_annuity`,
`claims_guarantee`, `bwr_alloc`, `res_guar`.

0 at both ends of the stretch: `res_tariff`, `zzr`, `claims_partial`, `claims_rider`, `loan_cf`,
`claims_annuity`, `claims_guarantee`, `bwr_alloc`, `res_guar`.

### `deltarecon-agent/testbed_sofortrente`, version 1

Immediate annuity, the model `products/sofortrente/Sofort_DE_S`. Model points: 1,837. The clock of
the core counts from issue.

Quantities: `pols_if`, `premiums`, `annuity_payments`, `claims_guarantee`, `claims_refund`,
`expenses`, `net_cf`, `res_tariff`, `zzr`, `claims_partial`, `claims_rider`, `claims_commutation`,
`claims_survivor`, `payments_suspended`, `recoveries`.

0 at both ends of the stretch: `res_tariff`, `zzr`, `claims_partial`, `claims_rider`,
`claims_commutation`, `claims_survivor`, `payments_suspended`, `recoveries`.

### `deltarecon-agent/testbed_berufsunfaehigkeit`, version 1

Disability insurance, the model `products/berufsunfaehigkeit/BU_DE_S`. Model points: 2,000. The
clock of the core counts from the valuation date.

Quantities: `pols_if`, `pols_actv`, `pols_dis`, `pols_runoff`, `pols_prem`, `premiums`,
`claims_bu_rente`, `claims_reintegration`, `claims_lapse`, `expenses`, `claim_expenses`, `net_cf`,
`res_tariff`, `zzr`, `claims_annuity_bonus`, `prem_deferred_cf`, `claims_lump_sum`, `res_claim`,
`pols_paid_up`, `claims_au`, `claims_ci`, `claims_care`, `claims_assist`, `surplus_payout`,
`prem_refund`, `pols_pending`.

0 at both ends of the stretch: `claims_lapse`, `res_tariff`, `zzr`, `claims_annuity_bonus`,
`prem_deferred_cf`, `claims_lump_sum`, `res_claim`, `pols_paid_up`, `claims_au`, `claims_ci`,
`claims_care`, `claims_assist`, `surplus_payout`, `prem_refund`, `pols_pending`.

### `deltarecon-agent/testbed_pflegerentenversicherung`, version 1

Long-term care annuity, the model `products/pflegerentenversicherung/Pflege_DE_S`. Model points:
2,000. The clock of the core counts from issue.

Quantities: `pols_if`, `pols_act`, `pols_care`, `pols_prem`, `premiums`, `claims_annuity`,
`claims_lapse`, `claims_death`, `expenses`, `claim_expenses`, `net_cf`, `res_tariff`, `zzr`,
`claims_partial`, `claims_rider`, `claims_annuity_bonus`, `claims_lump_sum`, `res_claim`,
`pols_paid_up`, `prem_waived`, `res_active`.

0 at both ends of the stretch: `res_tariff`, `zzr`, `claims_partial`, `claims_rider`,
`claims_annuity_bonus`, `claims_lump_sum`, `res_claim`, `pols_paid_up`, `prem_waived`, `res_active`.

