"""The stages of the GETTSIM adapter: what is computed from each table of the core.

The core ships 16 tables of test input as CSV files. Each is one stage. Which columns of a table
are inputs and which quantities are computed from it does not stand in the table; it stands in
the test module of the core that reads the table. The lists below are written by hand from the
test modules of the first state of the development stretch,
``1f11c71fc0f63f6160fbae065bb7bd73c6a6aaa3``, as names only. They are the same for every state:
a later state is computed from the same inputs for the same quantities, under the names of the
first state. Where a later state calls a column or a table by another name, ``COLUMN_RENAMES``
and ``TABLE_RENAMES`` say so, keyed by the revision that renames it.

Per stage:

- ``table``: the name of the table without ``test_dfs_`` and ``.csv``; the id of a model point
  starts with it. ``file`` is the file name at the first state.
- ``inputs``: the columns the test module passes to the core, in its order. No other column of
  the table is read, apart from the person, the year and the month that name a row. Above all,
  the columns of expected values are never read.
- ``targets``: the quantities, in the order of the test module. ``UNITS`` holds the unit of each.
- ``overriding``: the input columns that stand in for a function of the core
  (``columns_overriding_functions``).
- ``derived``: columns the test module computes from input columns before the call, each a sum
  over a group of rows.
- ``replaced``: functions of the core the test module replaces before the call, each by a sum
  over a group of rows.
- ``date``: how the policy date is formed. ``None`` passes the year as a whole number, which the
  core reads as 1 January; otherwise a text with ``{year}`` and ``{month}``.
- ``month``: the column that splits the rows of a year into groups of their own, or ``None``.
- ``calls``: ``per_target`` computes one quantity per call of the core, ``all_targets`` all in one.

``COLUMN_KINDS`` holds the kind of each column of a model point table that is a key or a
category, by its name at the first state; every other column is a number.

``DOMAIN.md`` beside this module describes the stages for a reader; a test holds the two together.
This module uses the standard library alone and imports nothing.
"""
from __future__ import annotations

from dataclasses import dataclass

PERSON = "p_id"        # the key of a person in a table
YEAR = "jahr"          # the calendar year of a row
TABLE_FOLDER = "gettsim/tests/test_data"
STAGE_PREFIX = "gettsim_"   # a stage is named gettsim_<table>
TIME_BASIS = "calendar_year"

EUR_MONTH = "EUR per month"
EUR_YEAR = "EUR per year"
SHARE = "share"
BOOLEAN = "boolean"
CHILDREN = "children"
POINTS = "Entgeltpunkte"

# The unit of every quantity. A name means the same in every stage that computes it.
UNITS = {
    "alleinerziehend_freib_tu": EUR_YEAR,
    "alleinerziehenden_mehrbedarf_hh": SHARE,
    "altersfreib": EUR_YEAR,
    "anz_mehrlinge_anspruch": CHILDREN,
    "abgelt_st_tu": EUR_YEAR,
    "arbeitsl_geld_2_brutto_eink_hh": EUR_MONTH,
    "arbeitsl_geld_2_eink": EUR_MONTH,
    "arbeitsl_geld_2_eink_hh": EUR_MONTH,
    "arbeitsl_geld_2_m_hh": EUR_MONTH,
    "arbeitsl_geld_m": EUR_MONTH,
    "arbeitsl_v_beitr_m": EUR_MONTH,
    "berechtigt_für_geschw_bonus": BOOLEAN,
    "eink_anr_frei": EUR_MONTH,
    "eink_st_tu": EUR_YEAR,
    "elterngeld_m": EUR_MONTH,
    "elternzeit_anspruch": BOOLEAN,
    "entgeltpunkte_update": POINTS,
    "ges_krankenv_beitr_m": EUR_MONTH,
    "kinderfreib_tu": EUR_YEAR,
    "kindergeld_m": EUR_MONTH,
    "kindergeld_m_hh": EUR_MONTH,
    "kindergeld_m_tu": EUR_MONTH,
    "kindergeld_m_tu_basis": EUR_MONTH,
    "kinderzuschlag_m_hh": EUR_MONTH,
    "kinderzuschlag_m_vorläufig": EUR_MONTH,
    "kost_unterk_m_hh": EUR_MONTH,
    "pflegev_beitr_m": EUR_MONTH,
    "regelbedarf_m_hh": EUR_MONTH,
    "regelsatz_m_hh": EUR_MONTH,
    "rente_anspr_m": EUR_MONTH,
    "rentenv_beitr_m": EUR_MONTH,
    "soli_st_tu": EUR_YEAR,
    "sozialv_beitr_m": EUR_MONTH,
    "st_kein_kind_freib_tu": EUR_YEAR,
    "st_kind_freib_tu": EUR_YEAR,
    "sum_brutto_eink": EUR_YEAR,
    "unterhaltsvors_m": EUR_MONTH,
    "unterhaltsvors_m_hh": EUR_MONTH,
    "vorsorge": EUR_YEAR,
    "wohngeld_basis_hh": EUR_MONTH,
    "wohngeld_m_hh": EUR_MONTH,
    "zu_verst_eink_kein_kinderfreib_tu": EUR_YEAR,
    "zu_verst_eink_kinderfreib_tu": EUR_YEAR,
}

# The first column of a model point table: the id of the model point.
MODEL_POINT_ID = "model_point_id"
KEY, CATEGORY, NUMBER = "key", "category", "number"
# The kind of a column of a model point table, by its name at the first state, as the maintainer
# confirmed them on 2026-12-18: the id, the person, the household and the tax unit are keys; ten
# truth values and the rent level are categories. Every other column the worker reads is a
# number, the year, the month and the degree of disability among them. No column is a date.
COLUMN_KINDS = {
    MODEL_POINT_ID: KEY, "p_id": KEY, "hh_id": KEY, "tu_id": KEY,
    "alleinerziehend": CATEGORY, "bewohnt_eigentum_hh": CATEGORY, "hat_kinder": CATEGORY, "in_ausbildung": CATEGORY,
    "kind": CATEGORY, "kindergeld_anspruch": CATEGORY, "prv_krankenv": CATEGORY, "rentner": CATEGORY,
    "selbstständig": CATEGORY, "wohnort_ost": CATEGORY, "mietstufe": CATEGORY,
}


def column_kind(name: str) -> str:
    """The kind of the column ``name``, a name of the first state, in a model point table."""
    return COLUMN_KINDS.get(name, NUMBER)


@dataclass(frozen=True)
class GroupSum:
    """A column or a function that is the sum of the column ``of`` over the rows with one value
    of the column ``by``, times ``times`` when given. As a derived column it stands on every row
    of the group; as a replaced function it yields one value per group."""

    name: str
    of: str
    by: str
    times: int | None = None


@dataclass(frozen=True)
class Stage:
    table: str
    inputs: tuple[str, ...]
    targets: tuple[str, ...]
    overriding: tuple[str, ...] = ()
    derived: tuple[GroupSum, ...] = ()
    replaced: tuple[GroupSum, ...] = ()
    date: str | None = None
    month: str | None = None
    calls: str = "per_target"

    @property
    def id(self) -> str:
        return STAGE_PREFIX + self.table

    @property
    def file(self) -> str:
        return f"test_dfs_{self.table}.csv"

    @property
    def quantities(self) -> list[tuple[str, str]]:
        """Name and unit of each quantity, in the order of the stage."""
        return [(name, UNITS[name]) for name in self.targets]

    @property
    def read(self) -> tuple[str, ...]:
        """The columns the worker reads from the table, each once: the inputs, the person, the
        year, and the month where the stage has one."""
        return tuple(dict.fromkeys([*self.inputs, PERSON, YEAR, *([self.month] if self.month else [])]))


@dataclass(frozen=True)
class Rename:
    """From the revision ``revision`` on, the core says ``new`` where the first state says ``old``."""

    revision: str
    old: str
    new: str


# A column of the core under another name: an input, an overriding column, or a quantity.
COLUMN_RENAMES = (
    Rename("aac3c3a55361429fc8c06a8e702e2280a401779d", "kindergeld_m_tu_basis", "kindergeld_m_basis_tu"),
    Rename("7e9a386b2320139e32023d42926aabdb0a223bcb", "kaltmiete_m_hh", "bruttokaltmiete_m_hh"),
)
# The file of a table under another name.
TABLE_RENAMES = (
    Rename("1685e7b6acea5dc493a19069a727138a09dc8e36", "test_dfs_wg.csv", "test_dfs_wohngeld.csv"),
)

_STAGES = (
    Stage(
        table="alg2",
        inputs=(
            "p_id", "hh_id", "tu_id", "kind", "alter", "kaltmiete_m_hh", "heizkosten_m_hh", "wohnfläche_hh",
            "bewohnt_eigentum_hh", "alleinerziehend", "bruttolohn_m", "ges_rente_m", "kapital_eink_m",
            "arbeitsl_geld_m", "sonstig_eink_m", "eink_selbst_m", "vermiet_eink_m", "eink_st_tu", "soli_st_tu",
            "sozialv_beitr_m", "kindergeld_m_hh", "unterhaltsvors_m", "elterngeld_m", "jahr",
        ),
        targets=(
            "arbeitsl_geld_2_brutto_eink_hh", "alleinerziehenden_mehrbedarf_hh", "regelbedarf_m_hh",
            "regelsatz_m_hh", "kost_unterk_m_hh", "unterhaltsvors_m_hh", "eink_anr_frei", "arbeitsl_geld_2_eink",
            "arbeitsl_geld_2_eink_hh",
        ),
        overriding=(
            "arbeitsl_geld_m", "soli_st_tu", "kindergeld_m_hh", "unterhaltsvors_m", "elterngeld_m", "eink_st_tu",
            "sozialv_beitr_m",
        ),
    ),
    Stage(
        table="eltg",
        inputs=(
            "hh_id", "tu_id", "p_id", "kind", "bruttolohn_m", "bruttolohn_vorj_m", "wohnort_ost", "eink_st_m",
            "soli_st_m", "sozialv_beitr_m", "geburtsjahr", "geburtsmonat", "geburtstag", "m_elterngeld_mut",
            "m_elterngeld_vat", "m_elterngeld", "jahr",
        ),
        targets=("elterngeld_m", "berechtigt_für_geschw_bonus", "anz_mehrlinge_anspruch", "elternzeit_anspruch"),
        overriding=("soli_st_tu", "sozialv_beitr_m", "eink_st_tu"),
        derived=(
            GroupSum("soli_st_tu", of="soli_st_m", by="tu_id", times=12),
            GroupSum("eink_st_tu", of="eink_st_m", by="tu_id", times=12),
        ),
    ),
    Stage(
        table="favorability_check",
        inputs=(
            "hh_id", "tu_id", "p_id", "kind", "st_kein_kind_freib_tu", "st_kind_freib_tu", "abgelt_st_tu",
            "kindergeld_m_basis", "kindergeld_m_tu_basis", "jahr",
        ),
        targets=("eink_st_tu", "kindergeld_m", "kindergeld_m_hh", "kindergeld_m_tu"),
        overriding=(
            "st_kein_kind_freib_tu", "st_kind_freib_tu", "abgelt_st_tu", "kindergeld_m_basis",
            "kindergeld_m_tu_basis",
        ),
    ),
    Stage(
        table="kindergeld",
        inputs=("hh_id", "tu_id", "p_id", "alter", "arbeitsstunden_w", "in_ausbildung", "bruttolohn_m"),
        targets=("kindergeld_m_tu_basis",),
    ),
    Stage(
        table="kiz",
        inputs=(
            "p_id", "hh_id", "tu_id", "kind", "alter", "arbeitsstunden_w", "bruttolohn_m", "in_ausbildung",
            "kaltmiete_m_hh", "heizkosten_m_hh", "alleinerziehend", "kindergeld_anspruch",
            "alleinerziehenden_mehrbedarf_hh", "arbeitsl_geld_2_brutto_eink_hh", "arbeitsl_geld_2_eink_hh",
            "kindergeld_m_hh", "unterhaltsvors_m", "jahr",
        ),
        targets=("kinderzuschlag_m_vorläufig",),
        overriding=(
            "alleinerziehenden_mehrbedarf_hh", "arbeitsl_geld_2_eink_hh", "kindergeld_m_hh", "unterhaltsvors_m",
            "arbeitsl_geld_2_brutto_eink_hh", "kindergeld_anspruch",
        ),
    ),
    Stage(
        table="pensions",
        inputs=(
            "p_id", "hh_id", "tu_id", "bruttolohn_m", "wohnort_ost", "alter", "jahr", "geburtsjahr",
            "entgeltpunkte",
        ),
        targets=("rente_anspr_m", "entgeltpunkte_update"),
        date="{year}-07-01",
    ),
    Stage(
        table="prio",
        inputs=(
            "p_id", "hh_id", "tu_id", "kind", "rentner", "alter", "vermögen_hh", "kinderzuschlag_m_vorläufig",
            "wohngeld_basis_hh", "regelbedarf_m_hh", "kindergeld_m_hh", "unterhaltsvors_m_hh",
            "arbeitsl_geld_2_eink_hh", "geburtsjahr", "jahr",
        ),
        targets=("kinderzuschlag_m_hh", "wohngeld_m_hh", "arbeitsl_geld_2_m_hh"),
        overriding=(
            "kinderzuschlag_m_vorläufig", "wohngeld_basis_hh", "regelbedarf_m_hh", "kindergeld_m_hh",
            "unterhaltsvors_m_hh", "arbeitsl_geld_2_eink_hh",
        ),
    ),
    Stage(
        table="soli",
        inputs=("p_id", "hh_id", "tu_id", "kind", "st_kind_freib_tu", "abgelt_st_tu"),
        targets=("soli_st_tu",),
        overriding=("st_kind_freib_tu", "abgelt_st_tu"),
    ),
    Stage(
        table="ssc",
        inputs=(
            "p_id", "hh_id", "tu_id", "bruttolohn_m", "wohnort_ost", "alter", "selbstständig", "hat_kinder",
            "eink_selbst_m", "ges_rente_m", "prv_krankenv", "jahr",
        ),
        targets=(
            "sozialv_beitr_m", "rentenv_beitr_m", "arbeitsl_v_beitr_m", "ges_krankenv_beitr_m", "pflegev_beitr_m",
        ),
    ),
    Stage(
        table="tax_sched",
        inputs=(
            "p_id", "hh_id", "tu_id", "kind", "zu_verst_eink_kein_kinderfreib", "zu_verst_eink_kinderfreib",
            "brutto_eink_5",
        ),
        targets=("st_kein_kind_freib_tu", "st_kind_freib_tu", "abgelt_st_tu", "soli_st_tu"),
        overriding=("zu_verst_eink_kein_kinderfreib_tu", "zu_verst_eink_kinderfreib_tu", "brutto_eink_5"),
        derived=(
            GroupSum("zu_verst_eink_kein_kinderfreib_tu", of="zu_verst_eink_kein_kinderfreib", by="tu_id"),
            GroupSum("zu_verst_eink_kinderfreib_tu", of="zu_verst_eink_kinderfreib", by="tu_id"),
        ),
    ),
    Stage(
        table="tax_transfer",
        inputs=(
            "hh_id", "tu_id", "p_id", "vermögen_hh", "bruttolohn_m", "alter", "selbstständig", "wohnort_ost",
            "hat_kinder", "eink_selbst_m", "ges_rente_m", "prv_krankenv", "prv_rente_beitr_m", "bruttolohn_vorj_m",
            "arbeitsl_lfdj_m", "arbeitsl_vorj_m", "arbeitsl_vor2j_m", "arbeitsstunden_w", "geburtsjahr",
            "geburtstag", "geburtsmonat", "mietstufe", "entgeltpunkte", "kind", "rentner", "betreuungskost_m",
            "kapital_eink_m", "vermiet_eink_m", "kaltmiete_m_hh", "heizkosten_m_hh", "jahr_renteneintr",
            "behinderungsgrad", "wohnfläche_hh", "m_elterngeld", "m_elterngeld_vat", "m_elterngeld_mut",
            "in_ausbildung", "alleinerziehend", "bewohnt_eigentum_hh", "immobilie_baujahr_hh", "sonstig_eink_m",
            "jahr",
        ),
        targets=(
            "rentenv_beitr_m", "arbeitsl_v_beitr_m", "ges_krankenv_beitr_m", "pflegev_beitr_m", "arbeitsl_geld_m",
            "rente_anspr_m", "entgeltpunkte_update", "abgelt_st_tu", "soli_st_tu", "kindergeld_m",
            "kindergeld_m_tu", "eink_st_tu", "unterhaltsvors_m", "regelsatz_m_hh", "kost_unterk_m_hh",
            "unterhaltsvors_m_hh", "kinderzuschlag_m_hh", "wohngeld_m_hh", "arbeitsl_geld_2_m_hh",
        ),
        calls="all_targets",
    ),
    Stage(
        table="uhv",
        inputs=(
            "p_id", "hh_id", "tu_id", "alleinerziehend", "alter", "bruttolohn_m", "sonstig_eink_m",
            "kapital_eink_m", "vermiet_eink_m", "eink_selbst_m", "arbeitsl_geld_m", "ges_rente_m", "jahr", "monat",
        ),
        targets=("unterhaltsvors_m",),
        overriding=("arbeitsl_geld_m",),
        date="{year}-{month}",
        month="monat",
    ),
    Stage(
        table="ui",
        inputs=(
            "p_id", "hh_id", "tu_id", "bruttolohn_vorj_m", "wohnort_ost", "kind", "arbeitsl_lfdj_m",
            "arbeitsl_vorj_m", "arbeitsl_vor2j_m", "ges_rente_m", "arbeitsstunden_w", "alter", "jahr",
        ),
        targets=("arbeitsl_geld_m",),
    ),
    Stage(
        table="vorsorge",
        inputs=(
            "p_id", "tu_id", "hh_id", "bruttolohn_m", "kind", "prv_rente_beitr_m", "rentenv_beitr_m",
            "arbeitsl_v_beitr_m", "pflegev_beitr_m", "jahr", "ges_krankenv_beitr_m",
        ),
        targets=("vorsorge",),
        overriding=("ges_krankenv_beitr_m", "arbeitsl_v_beitr_m", "pflegev_beitr_m", "rentenv_beitr_m"),
    ),
    Stage(
        table="wg",
        inputs=(
            "p_id", "hh_id", "tu_id", "kind", "kaltmiete_m_hh", "alleinerziehend", "alter", "immobilie_baujahr_hh",
            "kindergeld_anspruch", "mietstufe", "bruttolohn_m", "ges_rente_m", "ertragsanteil", "elterngeld_m",
            "arbeitsl_geld_m", "sonstig_eink_m", "unterhaltsvors_m", "brutto_eink_1", "brutto_eink_4",
            "brutto_eink_5", "brutto_eink_6", "eink_st_m", "rentenv_beitr_m", "ges_krankenv_beitr_m",
            "behinderungsgrad", "jahr",
        ),
        targets=("wohngeld_basis_hh",),
        overriding=(
            "elterngeld_m", "arbeitsl_geld_m", "unterhaltsvors_m", "ertragsanteil", "brutto_eink_1",
            "brutto_eink_4", "brutto_eink_5", "brutto_eink_6", "ges_krankenv_beitr_m", "rentenv_beitr_m",
            "kindergeld_anspruch",
        ),
        replaced=(GroupSum("eink_st_tu", of="eink_st_m", by="tu_id"),),
    ),
    Stage(
        table="zve",
        inputs=(
            "p_id", "hh_id", "tu_id", "bruttolohn_m", "betreuungskost_m", "eink_selbst_m", "kapital_eink_m",
            "vermiet_eink_m", "jahr_renteneintr", "ges_rente_m", "arbeitsstunden_w", "in_ausbildung", "kind",
            "behinderungsgrad", "rentenv_beitr_m", "prv_rente_beitr_m", "arbeitsl_v_beitr_m", "pflegev_beitr_m",
            "alleinerziehend", "alter", "jahr", "wohnort_ost", "ges_krankenv_beitr_m",
        ),
        targets=(
            "zu_verst_eink_kein_kinderfreib_tu", "zu_verst_eink_kinderfreib_tu", "kinderfreib_tu", "altersfreib",
            "alleinerziehend_freib_tu", "sum_brutto_eink",
        ),
        overriding=("ges_krankenv_beitr_m", "arbeitsl_v_beitr_m", "pflegev_beitr_m", "rentenv_beitr_m"),
    ),
)

# Every stage by its id, in the order of the tables.
STAGES = {stage.id: stage for stage in _STAGES}
