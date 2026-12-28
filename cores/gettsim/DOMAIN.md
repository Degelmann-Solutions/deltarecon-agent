# Domain references of the GETTSIM adapter

This text says what the results of `gettsim_adapter.py` mean. The adapter declares 16 stages.
Each stage `gettsim_<table>` names the domain reference `deltarecon-agent/gettsim_<table>`,
version 1. The sections up to "Environment" belong to the domain reference of every stage; the
section "Stages" holds what differs.

The core is `https://github.com/ttsim-dev/gettsim`, a model of the German tax and transfer
system. The stage lists are taken from its state `1f11c71fc0f63f6160fbae065bb7bd73c6a6aaa3`,
the first state of the development stretch.

Status: confirmed. The name of the time basis, the statements on the selection, the units, the
levels, the signs and the meanings of the quantities, and the sentence on the currency were
read from the code and the parameter files of the core at the first state. The maintainer
confirmed them as written on 2026-12-15, in the pull request that added this text.

## Stages and quantities

At the first state the core ships 16 tables of test input, one per topic, as
`gettsim/tests/test_data/test_dfs_<table>.csv`. Each table is one stage. A table holds input
columns and columns of expected values side by side. Which columns are inputs, and which
quantities are computed, stands in the test module of the core that reads the table.

- The quantities of a stage are the targets its test module computes at the first state.
- They carry the names of the first state in every run, also where a later state calls the
  quantity by another name (see "Renamed names").
- Only the input columns are read. The columns of expected values are never read: what a state
  computes is the result, not what a table expects.

## Model point

A model point is one row of the table: one person in one year. Its id is
`<table>/<p_id>/<jahr>`, for example `kindergeld/3/2019`: the name of the table without
`test_dfs_` and `.csv`, the key of the person, and the calendar year of the row. Every row of a
table is a model point, also the rows of years that the test module of the first state does
not run. At the first state the 16 tables hold 292 model points.

An id names one row only where a table holds a person once per year. Every table of the first
state does. Inside the development stretch one table does not: `test_dfs_kindergeld.csv` holds
a pair of person and year more than once at 23 of the 36 states, from
`dde93b22756f3fd8ac48507f0ca151ffa29f96ea` to `fbdb15830ab8ec1d055a47ddfb9e88909e09a891` on
the first-parent line. It repeats one pair at the first 15 of these states and three pairs at
the last 8. DeltaRecon fails a model point id that a release holds more than once, so a run of
`gettsim_kindergeld` on the own table of such a state ends `failed` and writes no export, unless
its selection leaves the repeated ids out (see "Model point tables"). A run on the table of the
first state is not affected, whatever state computes it: a walk that holds `input_data` reads that
table at every state.

## Time basis

| Identifier | Period | Origin | Index |
|---|---|---|---|
| `calendar_year` | One calendar year. | None. The index is not counted from a date. | The calendar year of the row: period 2019 is the year 2019. |

A model point has exactly one period. The core computes one year and no projection, and the
years of a table are separate cases, not a time series of a person. All model points of a stage
stand on one calendar axis. Two runs pair the values of a model point by its year.

## Selection

1. The results of a model point do not depend on the selection. Every run computes the whole
   table; a subset run returns the values of a full run for the model points it names.
2. The values of a model point depend on the data of other rows: on the other members of its
   household and of its tax unit in the same year. No tax unit spans two households.
3. A sum of a quantity over model points is not an amount of money. A value of a household or
   of a tax unit stands on every member, so a sum counts it once per member.

## Units, levels and signs

| Unit | Meaning |
|---|---|
| `EUR per month` | An amount in euro for one month. |
| `EUR per year` | An amount in euro for one calendar year. |
| `share` | A fraction of another amount: 0.36 is 36 %. |
| `boolean` | 1 for true, 0 for false. |
| `children` | A number of children. |
| `Entgeltpunkte` | Earnings points of the statutory pension insurance. |

Where a parameter file of the core names a currency, it names the euro, also for the years
before 2002.

The level of a quantity is the unit it belongs to. A name that ends in `_hh` is a value of the
household, a name that ends in `_tu` a value of the tax unit; it stands on every member. Every
other quantity is a value of the person, unless the table of its stage says otherwise.

Signs: a tax and a contribution are positive when owed; a benefit is positive when paid to the
person, the tax unit or the household; an income is positive when received; an allowance and
a deduction are positive when they lower the amount they are taken from.

## How a state is computed

The adapter repeats what the test module of the stage does at the first state before it calls
the core. It does this in its own code; it runs no test of the core.

1. It reads the input columns of the table with the defaults of `pandas.read_csv`.
2. It groups the rows by year. A group is what the core computes together. In the stage
   `gettsim_uhv` the rows of a year are grouped by the month column `monat` as well.
3. It takes the input columns in the order of the test module. In two stages it adds columns
   that are sums over the tax unit:
   - `gettsim_eltg`: `soli_st_tu` is 12 times the sum of `soli_st_m`, and `eink_st_tu` is 12 times
     the sum of `eink_st_m`.
   - `gettsim_tax_sched`: `zu_verst_eink_kein_kinderfreib_tu` is the sum of
     `zu_verst_eink_kein_kinderfreib`, and `zu_verst_eink_kinderfreib_tu` the sum of
     `zu_verst_eink_kinderfreib`.
4. It sets up the policy environment of the core for the policy date. The date is 1 January of
   the year, with two exceptions:
   - `gettsim_pensions`: 1 July of the year.
   - `gettsim_uhv`: the first day of the month `monat` of the year.
5. In one stage it replaces a function of the core: in `gettsim_wg` the function `eink_st_tu`
   becomes the sum of the input column `eink_st_m` over the tax unit.
6. It calls the core once per quantity, each time with a policy environment set up anew and a
   copy of the rows. The stage `gettsim_tax_transfer` computes its 19 quantities in one call.
   The stage sections name the input columns that stand in for a function of the core
   (overriding columns). A stage with overriding columns shows a change in its own topic, not
   one upstream of it.

A truth value is exported as 1 or 0, every other value as the number the core returns, without
rounding. When the core raises for a group, every model point of the group fails. A model
point whose value is not a finite number fails alone.

## Parameters and classes of paths

The parameter inventory of a run holds every leaf of every YAML file directly in
`gettsim/parameters/` of the state, as a scalar named `<file>/<key>/<key>/...`, for example
`kindergeld.yaml/kindergeld/1975-01-01/1`. A key that is a date is written in ISO form, a
position in a list as its number from 0. A value that is a date is written in ISO form; a leaf
without a value as the text `null`; a number that is not finite as `inf`, `-inf` or `nan`; an
empty mapping or list as `{}` or `[]`. Names, notes and references of the files are leaves too.

A revision is classed by the paths it touches. These are the paths that differ between the
revision and the commit before it on the first-parent line; a merge is compared with its first
parent. A deleted path counts, and a moved file counts with both of its paths.

| Path | Class |
|---|---|
| `gettsim/parameters/*.yaml` | `parameter` |
| `gettsim/**/*.py` outside `gettsim/tests/` | `code` |
| `gettsim/tests/test_data/*.csv` | `data` |
| any other path | none |

The classes follow the paths. A class says what kind of file a revision touches, not that the
revision moves a value:

- A value set by law that stands in a Python module counts as `code`, although it is a
  parameter in substance.
- A note or a reference in a parameter file counts as `parameter`, although it is no value.
- A Python module that no stage loads counts as `code`.
- A changed header of a table counts as `data`, also when no row changes.

The classes belong to the repository, not to a stage: a revision that changes the table of one
stage carries `data` in the history of every stage. What a revision changes for one stage the
adapter says apart: the classes of the paths the stage uses, which are the paths of the classes
`code` and `parameter` and the table of the stage under each file name it has had, each only when
its content changes. The code and the parameters count for every stage, also a module the stage does
not load.

One revision fixes `code_state`, `parameter_set` and `input_data`. The adapter can hold
`input_data`, the table of the stage, while revisions are applied: the code and the parameters
are then those of the last enabled revision, and the table is that of the release. DeltaRecon
then names every revision that carries `data` as not shown (`not_shown`): its change of a table is
left out, while its changes of code and parameters are applied. Among them it names those that
change the table of the stage (`not_shown_for_stage`). The others change tables of other stages, so
nothing of their effect on this stage is left out.

A revision can also be split into elements, each a hunk of a file it changes, or a whole file it
adds, deletes, or changes when the file is not UTF-8 before or after, and any subset of them
applied to the state before it. The revisions between two states can be split together, and a
selection of their elements applied to the older state; one that leaves out an earlier element a
later one was made on is rejected. The split is of a stage. It takes the files of the classes
`code` and `parameter` and the table of the stage, under each file name the table has had; it
leaves out the tables of other stages, every path without a class, and a file whose content
stays the same, as when only its mode changes. A table element applies to the table the run
reads, which is that of the input data of the release. A test module in the package has no
class, so a subset keeps it as it was; the adapter runs no test of the core.

## Renamed names

Inside the development stretch the core renames two columns and one table. The adapter
translates them; the export and the model point tables keep the names of the first state.

| From revision | Name at the first state | Name from that revision on | Where it occurs |
|---|---|---|---|
| `aac3c3a55361429fc8c06a8e702e2280a401779d` | `kindergeld_m_tu_basis` | `kindergeld_m_basis_tu` | quantity of `gettsim_kindergeld`; input and overriding column of `gettsim_favorability_check` |
| `7e9a386b2320139e32023d42926aabdb0a223bcb` | `kaltmiete_m_hh` | `bruttokaltmiete_m_hh` | input of `gettsim_alg2`, `gettsim_kiz`, `gettsim_wg` and `gettsim_tax_transfer` |
| `1685e7b6acea5dc493a19069a727138a09dc8e36` | `test_dfs_wg.csv` | `test_dfs_wohngeld.csv` | table of `gettsim_wg` |

For a whole state, a rename applies to a commit that is the renaming revision or has it among
its ancestors. For the commit of the code it decides the names passed to the core; for the
commit of the table it decides the file name and the header that are read.

For a state that applies a subset of the elements of one or several revisions, the names follow
the content of that state. Of the names a column or the table file has had, the one that stands
there applies when it is exactly one; otherwise the name of the release the elements are applied
to, by the rule for a whole state. A column passed to the core counts as standing when it is a
whole word of a file of the class `code`; a column read from the table, when it is a name of the
header of that table; the table file, when the file is present. Code and table are judged each
for itself: a subset with the renaming code and without the renamed table passes the new name to
the core and reads the old one from the table. Half a rename is not bridged: code that holds
both names is passed the name of the release, and the model points fail on what the core then
raises. A subset that deletes the table file without adding it under another name leaves the
stage without a table, and the run ends with an error; one that adds the new file and keeps the
old one reads the file of the release.

## Model point tables

DeltaRecon's commands `model-points` and `breakdown` read the model points of a state through the
adapter. Per stage the adapter gives one table, named as the table of the stage without
`test_dfs_` and `.csv`, for example `kindergeld`: the table of input that a run of the same state
reads, as it stands in that state.

- The first column is `model_point_id`, the id of the model point as a run names it (see
  "Model point").
- The further columns are the columns a run reads, in the order of the table: the person `p_id`,
  the year `jahr`, the month `monat` in `gettsim_uhv`, and the input columns of the stage. Where
  the header holds a name twice, the first of the two columns is given. Columns of expected
  values, columns without a name and every other column are not given.
- A column carries its name of the first state, also where the state calls it otherwise (see
  "Renamed names"), so that a column of two states is compared under one name. A renamed table
  file keeps the name of its stage.
- The table holds every row, also the rows of model points a run leaves out of its selection.

The kind of each column, as the maintainer confirmed them on 2026-12-18:

| Kind | Columns |
|---|---|
| `key` | `model_point_id`, `p_id`, `hh_id`, `tu_id` |
| `category` | `alleinerziehend`, `bewohnt_eigentum_hh`, `hat_kinder`, `in_ausbildung`, `kind`, `kindergeld_anspruch`, `prv_krankenv`, `rentner`, `selbstständig`, `wohnort_ost`, `mietstufe` |
| `number` | every other column, `jahr`, `monat` and `behinderungsgrad` among them |

A key names a row, a household or a tax unit; it is no attribute of a model point. Ten of the
categories are truth values; `mietstufe` is a class of rent level, not an amount. No column is a
date: a date of birth stands in the three numbers `geburtsjahr`, `geburtsmonat` and
`geburtstag`.

A value is the text that stands in the table. No value is taken for a placeholder of an absent
value: an empty field is the missing value, and every other text is given as it stands. A truth
value is written `TRUE` or `FALSE`, except in two rows of the table of `gettsim_wg`, which write
`False` in `kind` and `alleinerziehend` at all 36 states of the development stretch: in
`test_dfs_wg.csv` and, after the rename, in `test_dfs_wohngeld.csv`. The table gives both
spellings, so a breakdown of `gettsim_wg` can list `FALSE` and `False` as two values of one
truth value.

The table is read as a run reads it: the first line is the header, an empty line and a line of
blanks are skipped, the fields of a row are read by the positions of the columns, a field a row
lacks is empty, and a surplus field is not read.

A run reads the table with pandas, which also accepts spellings that the number format of
DeltaRecon refuses, such as ` 2`, `+2`, `2.` and `NA`. The model point table gives the text, not
what pandas makes of it, so a state can run although the number format refuses a spelling in its
table. With such a spelling in `p_id` or `jahr` the adapter gives the row without an id, because
the id is formed from their whole numbers (`1.0` is 1); in a column of the kind `number` the value
is no number. No table of the 36 states of the development stretch holds such a spelling.

A table that holds a pair of person and year twice holds a model point id twice. The adapter
gives it as it stands.

What DeltaRecon makes of a row without an id, a row of a repeated id, and a row with a value that
is no number depends on the run:

- The row belongs to no model point of the run, because the selection leaves it out: DeltaRecon
  leaves the row out of the table, and `model-points` names it in the member `left_out` of its
  document. A run on the own table of a state that repeats a pair of person and year succeeds only
  with such a selection.
- The row belongs to a model point of the run: `model-points` and `breakdown` end with an error and
  write nothing. A row without an id shows as a model point of the run that the table lacks.

## Environment

The core runs in a worker process in a pinned environment, `environments/gettsim-development`:
Python 3.8.20 and the libraries of the cut-off date 2020-11-12, with PyYAML 5.4.1 as the one
exception (`environment/development.in`). A release identity names the environment in its
`engine_version` reference: the version of the adapter, the versions of Python, pandas, numpy,
networkx and PyYAML (as `yaml`), and the first 12 digits of the SHA-256 of the lock the
environment was built from (`environment/development.lock`). An environment built from another
lock therefore has another identity, also when these versions stay the same. A run whose worker
imports other versions ends with an error. The worker runs with a fixed hash seed and one numeric thread, so that a repeated run
writes the same bytes.

## Stages

Each table below lists the quantities of a stage in export order. "Model points" and "Years"
are those of the table at the first state.

### `deltarecon-agent/gettsim_alg2`, version 1

Table `test_dfs_alg2.csv`: basic income support (Arbeitslosengeld II). Model points: 22.
Years: 2005, 2006, 2009, 2011, 2013, 2018, 2019. Overriding columns: `arbeitsl_geld_m`,
`soli_st_tu`, `kindergeld_m_hh`, `unterhaltsvors_m`, `elterngeld_m`, `eink_st_tu`,
`sozialv_beitr_m`.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `arbeitsl_geld_2_brutto_eink_hh` | `EUR per month` | household | Income positive. | Gross income of the household that counts for basic income support. |
| 2 | `alleinerziehenden_mehrbedarf_hh` | `share` | household | Not negative. | Additional need of a single parent, as a share of the standard rate. |
| 3 | `regelbedarf_m_hh` | `EUR per month` | household | Need positive. | Standard need of the household: the standard rate and the cost of housing. |
| 4 | `regelsatz_m_hh` | `EUR per month` | household | Need positive. | Standard rate of the household, without the cost of housing. |
| 5 | `kost_unterk_m_hh` | `EUR per month` | household | Need positive. | Cost of housing that is recognised. |
| 6 | `unterhaltsvors_m_hh` | `EUR per month` | household | Paid positive. | Advance maintenance payments of the household. |
| 7 | `eink_anr_frei` | `EUR per month` | person | Positive lowers the counted income. | The part of the earnings that is not counted as income. |
| 8 | `arbeitsl_geld_2_eink` | `EUR per month` | person | Income positive, not negative. | Income counted against basic income support, after taxes, contributions and the part that is not counted. |
| 9 | `arbeitsl_geld_2_eink_hh` | `EUR per month` | household | Income positive, not negative. | The counted income of the household. |

### `deltarecon-agent/gettsim_eltg`, version 1

Table `test_dfs_eltg.csv`: parental allowance (Elterngeld). Model points: 26. Years: 2017,
2018, 2019. Overriding columns: `soli_st_tu`, `sozialv_beitr_m`, `eink_st_tu`; the two tax
columns are computed from the table, see "How a state is computed".

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `elterngeld_m` | `EUR per month` | person | Paid positive. | Parental allowance. |
| 2 | `berechtigt_für_geschw_bonus` | `boolean` | person | 1 or 0. | Whether the sibling bonus of the parental allowance applies. |
| 3 | `anz_mehrlinge_anspruch` | `children` | person | A count. | For a person entitled to parental leave, the children of a multiple birth beyond the first; otherwise 0. |
| 4 | `elternzeit_anspruch` | `boolean` | person | 1 or 0. | Whether the person is entitled to parental leave. |

### `deltarecon-agent/gettsim_favorability_check`, version 1

Table `test_dfs_favorability_check.csv`: the choice between child allowance and child benefit
(Günstigerprüfung). Model points: 11. Years: 2010, 2012, 2016, 2019. Overriding columns:
`st_kein_kind_freib_tu`, `st_kind_freib_tu`, `abgelt_st_tu`, `kindergeld_m_basis`,
`kindergeld_m_tu_basis`.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `eink_st_tu` | `EUR per year` | tax unit | Owed positive. | Income tax of the tax unit after the choice. |
| 2 | `kindergeld_m` | `EUR per month` | person | Paid positive. | Child benefit after the choice: zero where the child allowance is taken. |
| 3 | `kindergeld_m_hh` | `EUR per month` | household | Paid positive. | Child benefit of the household after the choice. |
| 4 | `kindergeld_m_tu` | `EUR per month` | tax unit | Paid positive. | Child benefit of the tax unit after the choice. |

### `deltarecon-agent/gettsim_kindergeld`, version 1

Table `test_dfs_kindergeld.csv`: child benefit (Kindergeld). Model points: 31. Years: 2000,
2002, 2010, 2011, 2013, 2019. No overriding column.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `kindergeld_m_tu_basis` | `EUR per month` | tax unit | Paid positive. | Child benefit of the tax unit before the choice between child allowance and child benefit. |

### `deltarecon-agent/gettsim_kiz`, version 1

Table `test_dfs_kiz.csv`: child supplement (Kinderzuschlag). Model points: 26. Years: 2006,
2009, 2011, 2013, 2016, 2017, 2019, 2020. Overriding columns: `alleinerziehenden_mehrbedarf_hh`,
`arbeitsl_geld_2_eink_hh`, `kindergeld_m_hh`, `unterhaltsvors_m`,
`arbeitsl_geld_2_brutto_eink_hh`, `kindergeld_anspruch`.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `kinderzuschlag_m_vorläufig` | `EUR per month` | household | Paid positive, not negative. | Child supplement before the check of wealth and before the priority among benefits. The amount of the household stands on every member. |

### `deltarecon-agent/gettsim_pensions`, version 1

Table `test_dfs_pensions.csv`: statutory old-age pension. Model points: 14. Years: 2010, 2012,
2015. Policy date: 1 July of the year. No overriding column.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `rente_anspr_m` | `EUR per month` | person | Paid positive, not negative. | Pension the person could claim on retiring: earnings points times access factor times pension value. |
| 2 | `entgeltpunkte_update` | `Entgeltpunkte` | person | A number of points. | Earnings points including those earned in the year. |

### `deltarecon-agent/gettsim_prio`, version 1

Table `test_dfs_prio.csv`: the priority among basic income support, housing benefit and child
supplement. Model points: 20. Years: 2006, 2009, 2011, 2013, 2014, 2016, 2019. Overriding
columns: `kinderzuschlag_m_vorläufig`, `wohngeld_basis_hh`, `regelbedarf_m_hh`,
`kindergeld_m_hh`, `unterhaltsvors_m_hh`, `arbeitsl_geld_2_eink_hh`.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `kinderzuschlag_m_hh` | `EUR per month` | household | Paid positive. | Child supplement paid to the household, after the check of wealth and the priority among benefits. |
| 2 | `wohngeld_m_hh` | `EUR per month` | household | Paid positive. | Housing benefit paid to the household, after the check of wealth and the priority among benefits. |
| 3 | `arbeitsl_geld_2_m_hh` | `EUR per month` | household | Paid positive. | Basic income support paid to the household, after the priority among benefits. |

### `deltarecon-agent/gettsim_soli`, version 1

Table `test_dfs_soli.csv`: solidarity surcharge. Model points: 6. Years: 1991, 1993, 1996,
1999, 2003, 2022. Overriding columns: `st_kind_freib_tu`, `abgelt_st_tu`.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `soli_st_tu` | `EUR per year` | tax unit | Owed positive. | Solidarity surcharge of the tax unit. |

### `deltarecon-agent/gettsim_ssc`, version 1

Table `test_dfs_ssc.csv`: social insurance contributions. Model points: 15. Years: 2002, 2010,
2018, 2019, 2020. No overriding column.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `sozialv_beitr_m` | `EUR per month` | person | Owed positive. | The person's contributions to the four social insurances below, together. |
| 2 | `rentenv_beitr_m` | `EUR per month` | person | Owed positive. | The person's contribution to the statutory pension insurance. |
| 3 | `arbeitsl_v_beitr_m` | `EUR per month` | person | Owed positive. | The person's contribution to the unemployment insurance. |
| 4 | `ges_krankenv_beitr_m` | `EUR per month` | person | Owed positive. | The person's contribution to the statutory health insurance. |
| 5 | `pflegev_beitr_m` | `EUR per month` | person | Owed positive. | The person's contribution to the long-term care insurance. |

### `deltarecon-agent/gettsim_tax_sched`, version 1

Table `test_dfs_tax_sched.csv`: the income tax schedule. Model points: 7. Years: 2009, 2012,
2015, 2018. Overriding columns: `zu_verst_eink_kein_kinderfreib_tu`,
`zu_verst_eink_kinderfreib_tu`, `brutto_eink_5`; the two columns of taxable income are computed
from the table, see "How a state is computed".

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `st_kein_kind_freib_tu` | `EUR per year` | tax unit | Owed positive. | Income tax of the tax unit on the taxable income without the child allowance. |
| 2 | `st_kind_freib_tu` | `EUR per year` | tax unit | Owed positive. | Income tax of the tax unit on the taxable income with the child allowance. |
| 3 | `abgelt_st_tu` | `EUR per year` | tax unit | Owed positive. | Flat tax on the capital income of the tax unit (Abgeltungsteuer). |
| 4 | `soli_st_tu` | `EUR per year` | tax unit | Owed positive. | Solidarity surcharge of the tax unit. |

### `deltarecon-agent/gettsim_tax_transfer`, version 1

Table `test_dfs_tax_transfer.csv`: the whole tax and transfer system. Model points: 14. Year:
2019. No overriding column: every quantity is computed from the basic inputs, so this stage
shows a change anywhere upstream. The table has no column of expected values. The 19
quantities are computed in one call.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `rentenv_beitr_m` | `EUR per month` | person | Owed positive. | The person's contribution to the statutory pension insurance. |
| 2 | `arbeitsl_v_beitr_m` | `EUR per month` | person | Owed positive. | The person's contribution to the unemployment insurance. |
| 3 | `ges_krankenv_beitr_m` | `EUR per month` | person | Owed positive. | The person's contribution to the statutory health insurance. |
| 4 | `pflegev_beitr_m` | `EUR per month` | person | Owed positive. | The person's contribution to the long-term care insurance. |
| 5 | `arbeitsl_geld_m` | `EUR per month` | person | Paid positive. | Unemployment benefit (Arbeitslosengeld). |
| 6 | `rente_anspr_m` | `EUR per month` | person | Paid positive, not negative. | Pension the person could claim on retiring. |
| 7 | `entgeltpunkte_update` | `Entgeltpunkte` | person | A number of points. | Earnings points including those earned in the year. |
| 8 | `abgelt_st_tu` | `EUR per year` | tax unit | Owed positive. | Flat tax on the capital income of the tax unit. |
| 9 | `soli_st_tu` | `EUR per year` | tax unit | Owed positive. | Solidarity surcharge of the tax unit. |
| 10 | `kindergeld_m` | `EUR per month` | person | Paid positive. | Child benefit after the choice between child allowance and child benefit. |
| 11 | `kindergeld_m_tu` | `EUR per month` | tax unit | Paid positive. | Child benefit of the tax unit after the choice. |
| 12 | `eink_st_tu` | `EUR per year` | tax unit | Owed positive. | Income tax of the tax unit after the choice. |
| 13 | `unterhaltsvors_m` | `EUR per month` | person | Paid positive. | Advance maintenance payment for the child. |
| 14 | `regelsatz_m_hh` | `EUR per month` | household | Need positive. | Standard rate of the household, without the cost of housing. |
| 15 | `kost_unterk_m_hh` | `EUR per month` | household | Need positive. | Cost of housing that is recognised. |
| 16 | `unterhaltsvors_m_hh` | `EUR per month` | household | Paid positive. | Advance maintenance payments of the household. |
| 17 | `kinderzuschlag_m_hh` | `EUR per month` | household | Paid positive. | Child supplement paid to the household. |
| 18 | `wohngeld_m_hh` | `EUR per month` | household | Paid positive. | Housing benefit paid to the household. |
| 19 | `arbeitsl_geld_2_m_hh` | `EUR per month` | household | Paid positive. | Basic income support paid to the household. |

### `deltarecon-agent/gettsim_uhv`, version 1

Table `test_dfs_uhv.csv`: advance maintenance payment (Unterhaltsvorschuss). Model points: 7.
Years: 2018, 2019. The rows of a year are grouped by the month column `monat`, and the policy
date is the first day of that month. Overriding column: `arbeitsl_geld_m`.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `unterhaltsvors_m` | `EUR per month` | person | Paid positive. | Advance maintenance payment for the child. |

### `deltarecon-agent/gettsim_ui`, version 1

Table `test_dfs_ui.csv`: unemployment benefit (Arbeitslosengeld). Model points: 11. Years:
2010, 2011, 2015, 2019. No overriding column.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `arbeitsl_geld_m` | `EUR per month` | person | Paid positive. | Unemployment benefit. |

### `deltarecon-agent/gettsim_vorsorge`, version 1

Table `test_dfs_vorsorge.csv`: deduction of provident expenses from taxable income. Model
points: 12. Years: 2004, 2005, 2010, 2012, 2025. Overriding columns: `ges_krankenv_beitr_m`,
`arbeitsl_v_beitr_m`, `pflegev_beitr_m`, `rentenv_beitr_m`.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `vorsorge` | `EUR per year` | person | Positive lowers the taxable income. | Deductible provident expenses (Vorsorgeaufwendungen). |

### `deltarecon-agent/gettsim_wg`, version 1

Table `test_dfs_wg.csv`: housing benefit (Wohngeld). Model points: 40. Years: 2006, 2009, 2013,
2016, 2018, 2019. Overriding columns: `elterngeld_m`, `arbeitsl_geld_m`, `unterhaltsvors_m`,
`ertragsanteil`, `brutto_eink_1`, `brutto_eink_4`, `brutto_eink_5`, `brutto_eink_6`,
`ges_krankenv_beitr_m`, `rentenv_beitr_m`, `kindergeld_anspruch`. The function `eink_st_tu` of
the core is replaced, see "How a state is computed".

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `wohngeld_basis_hh` | `EUR per month` | household | Paid positive. | Housing benefit of the household before the check of wealth and before the priority among benefits. |

### `deltarecon-agent/gettsim_zve`, version 1

Table `test_dfs_zve.csv`: taxable income (zu versteuerndes Einkommen). Model points: 30. Years:
2005, 2009, 2010, 2012, 2018, 2019. Overriding columns: `ges_krankenv_beitr_m`,
`arbeitsl_v_beitr_m`, `pflegev_beitr_m`, `rentenv_beitr_m`.

| # | Name | Unit | Level | Sign | Meaning |
|---|---|---|---|---|---|
| 1 | `zu_verst_eink_kein_kinderfreib_tu` | `EUR per year` | tax unit | Income positive, not negative. | Taxable income of the tax unit without the child allowance. |
| 2 | `zu_verst_eink_kinderfreib_tu` | `EUR per year` | tax unit | Income positive. | Taxable income of the tax unit less the child allowance. |
| 3 | `kinderfreib_tu` | `EUR per year` | tax unit | Positive lowers the taxable income. | Child allowance of the tax unit. |
| 4 | `altersfreib` | `EUR per year` | person | Positive lowers the taxable income. | Tax allowance for the elderly (Altersentlastungsbetrag). |
| 5 | `alleinerziehend_freib_tu` | `EUR per year` | tax unit | Positive lowers the taxable income. | Tax allowance for single parents. |
| 6 | `sum_brutto_eink` | `EUR per year` | person | Income positive. | Sum of the person's gross incomes that are taxed by the schedule; from 2009 without capital income. |
