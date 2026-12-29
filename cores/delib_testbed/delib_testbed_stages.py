"""The stages of the delib-testbed adapter: one per product of the core, with its quantities, and the
kinds of the columns of its model points.

The core holds one model per product, in ``products/<product>/<model>``, on cells all products share,
in ``core/Core``. A stage computes one product on the model points of the stock (``points/``).

The quantities of a stage are the columns of the statement of the core, ``result_cf``, under their
names there and in their order there, all but ``liability_cf``: it is ``net_cf`` with the opposite sign
in every product, and would double every deviation of it. The lists are those of the first state of
the development stretch, ``3efd34e37467ee6fcbce5094d8d8e6e6ad91d8f3``, and hold at every state of it.

``DOMAIN.md`` beside this module describes the stages for a reader; a test holds the two together.
This module uses the standard library alone and imports nothing of the repository.
"""
from __future__ import annotations

from dataclasses import dataclass

TIME_BASIS = "projection_month"
MODEL_POINT_ID = "point_id"  # the column of the stock that names a model point
LEFT_OUT = "liability_cf"    # the column of the statement that is no quantity


@dataclass(frozen=True)
class Product:
    """One product: its folder below ``products/``, the folder of its model below that, and its quantities."""

    folder: str
    model: str
    names: tuple[str, ...]

    @property
    def stage(self) -> str:
        return f"testbed_{self.folder}"

    @property
    def quantities(self) -> list[tuple[str, str]]:
        """Name and unit of each quantity."""
        return [(name, unit(name)) for name in self.names]


def unit(quantity: str) -> str:
    """A count of policies, an amount per policy, or an amount of the policies in force."""
    return "policies" if quantity.startswith("pols_") else "EUR per policy" if quantity.endswith("_pp") else "EUR"


PRODUCTS = (
    Product("kapitallebensversicherung", "KLV_DE_S", (
        "pols_if", "premiums", "claims_death", "claims_maturity", "claims_lapse", "expenses", "commissions",
        "net_cf", "res_tariff", "zzr", "claims_partial", "claims_rider", "loan_cf",
    )),
    Product("risikolebensversicherung", "RLV_DE_S", (
        "pols_if", "premiums", "claims_death", "claims_lapse", "claims_maturity", "expenses", "commissions",
        "net_cf", "res_tariff", "zzr", "claims_rider", "prem_deferred_cf", "claims_advance", "claims_surrender",
        "prem_guaranteed", "surplus_death_bonus",
    )),
    Product("klassische_rentenversicherung", "RV_DE_S", (
        "pols_if", "pols_annuity", "premiums", "claims_death", "claims_lapse", "claims_commutation",
        "annuity_payments", "expenses", "net_cf", "res_tariff", "zzr", "claims_partial", "claims_rider",
        "loan_cf", "claims_annuity_bonus", "claims_guarantee", "claims_survivor", "bwr_alloc", "annuity_guar",
    )),
    Product("basisrente", "Basis_DE_S", (
        "pols_if", "pols_paying", "premiums", "claims_death", "claims_annuity", "claims_survivor", "expenses",
        "commissions", "net_cf", "res_tariff", "zzr", "claims_rider", "claims_commutation", "transfer_in",
        "transfer_out", "fees_event", "premiums_topup",
    )),
    Product("riester_rente", "Riester_DE_S", (
        "pols_if", "pols_annuity_pay", "premiums", "zulagen", "claims_death", "claims_lapse", "claims_transfer",
        "claims_lumpsum", "claims_commutation", "claims_annuity", "expenses", "commissions", "net_cf",
        "res_tariff", "zzr", "claims_partial", "claims_rider", "claims_annuity_bonus", "claims_survivor",
        "transfer_in", "claims_va", "zulagen_reclaimed", "subsidy_withheld", "garantieluecke_cf",
    )),
    Product("fondsgebundene_rentenversicherung", "FRV_DE_S", (
        "pols_if", "premiums", "prem_to_av", "charge_acq", "charge_admin_prem", "charge_admin_fund",
        "charge_policy_fee", "charge_risk", "stornoabzug", "withdrawals", "claims_death", "claims_lapse",
        "claims_maturity", "av_releases", "death_strain", "expenses", "commissions", "net_cf", "res_tariff",
        "zzr", "claims_rider", "claims_annuity", "fees_event", "av_conv", "av_guard", "guar_value",
        "guar_shortfall", "surplus_credit", "kickback_cf", "guarantee_fee", "annuity_guar_pp", "annuity_curr_pp",
    )),
    Product("indexpolice", "Index_DE_S", (
        "pols_if", "premiums", "claims_death", "claims_lapse", "claims_maturity", "expenses", "net_cf",
        "res_tariff", "zzr", "claims_partial", "claims_rider", "loan_cf", "claims_annuity", "claims_guarantee",
        "bwr_alloc", "res_guar",
    )),
    Product("sofortrente", "Sofort_DE_S", (
        "pols_if", "premiums", "annuity_payments", "claims_guarantee", "claims_refund", "expenses", "net_cf",
        "res_tariff", "zzr", "claims_partial", "claims_rider", "claims_commutation", "claims_survivor",
        "payments_suspended", "recoveries",
    )),
    Product("berufsunfaehigkeit", "BU_DE_S", (
        "pols_if", "pols_actv", "pols_dis", "pols_runoff", "pols_prem", "premiums", "claims_bu_rente",
        "claims_reintegration", "claims_lapse", "expenses", "claim_expenses", "net_cf", "res_tariff", "zzr",
        "claims_annuity_bonus", "prem_deferred_cf", "claims_lump_sum", "res_claim", "pols_paid_up", "claims_au",
        "claims_ci", "claims_care", "claims_assist", "surplus_payout", "prem_refund", "pols_pending",
    )),
    Product("pflegerentenversicherung", "Pflege_DE_S", (
        "pols_if", "pols_act", "pols_care", "pols_prem", "premiums", "claims_annuity", "claims_lapse",
        "claims_death", "expenses", "claim_expenses", "net_cf", "res_tariff", "zzr", "claims_partial",
        "claims_rider", "claims_annuity_bonus", "claims_lump_sum", "res_claim", "pols_paid_up", "prem_waived",
        "res_active",
    )),
)
STAGES = {product.stage: product for product in PRODUCTS}

# --- the kinds of the columns of a model point ------------------------------------------------

# Columns that name a model point or a contract; never an attribute.
KEYS = frozenset({"point_id", "policy_id", "contract_id", "host_policy_id"})
DATES = frozenset({"issue_date"})
# Amounts, rates, ages, years, months and counts. Every other column is a category: a value of a list,
# the name of a table or a scenario, and a column that is 0 or 1 alone.
NUMBERS = frozenset({
    "accident_rider_sum", "acq_m_left_init", "acq_open_pp_init", "admin_res_pp_init", "adv_benefit_count_init",
    "adv_benefit_paid_init", "alpha_amort_pp_init", "annuitize_share", "annuity_duration_m_init",
    "annuity_esc_factor_init", "annuity_esc_rate", "annuity_guar_pp", "annuity_guarantee_m",
    "annuity_paid_cum_pp_init", "annuity_pp_init", "annuity_start_offset_m", "annuity_sur_guar_pp_init",
    "annuity_sur_pp_init", "annuity_term_m", "arrears_pp_init", "assist_count_init", "assist_paid_pp_init",
    "au_m_used_init", "au_uplift", "av_min_pp_init", "av_pp_init", "av_prem_ytd_pp_init",
    "av_spread_diff_pp_init", "av_sur_pp_init", "beitragssumme", "beitragsverrechnung", "benefit_end_age",
    "benefit_end_month", "benefit_pct_pg1", "benefit_pct_pg2", "benefit_pct_pg3", "benefit_pct_pg4",
    "benefit_pct_pg5", "benefit_term_max_m", "bfz_share", "birth_month", "birth_month2", "birth_year",
    "birth_year2", "bonus_annuity_pp_init", "bonus_res_pp_init", "bonus_si_init", "bu_rente_mth",
    "buz_prem_share", "bwr_key_init", "call_from_m", "capital_conv_pp_init", "care_bonus_share",
    "care_rider_annuity", "care_uplift_pct", "change_m", "child_birth_year", "ci_benefit_m", "ci_share",
    "claim_ack_m_left", "claim_duration_m_init", "claim_pending_m_init", "claims_count_init", "coinsurance_share",
    "collective_exit_m", "commute_guar_share", "contract_date_offset_m", "contrib_extra_pp", "contrib_fixed_pp",
    "contrib_ratio", "convert_m", "cover_end_age", "cover_end_month", "db_pct", "death_benefit_pct",
    "death_min_rate", "death_ratio", "death_topup_pp_init", "deferment_period_m", "deferral_instalments_left",
    "deferral_m_left", "deferred_prem_pp_init", "dementia_rider_annuity", "di_claim_end_age", "di_rider_annuity",
    "disability_degree_init", "duration_m_init", "dyn_end_m", "dyn_objections_init", "dyn_rate", "elect_w_init",
    "esc_max_m", "extend_m", "extend_term_m", "fund_switch_m", "fund_switches_used_init", "fund_units_init",
    "grade_duration_m_init", "guar_capital_pp", "guar_carve_out_cum_pp_init", "guar_level", "guar_pp_init",
    "guar_reduction_pp_init", "guarantee_fee_ann", "guarantee_m_left_init", "guarantee_period_m",
    "guarantee_period_m_next", "home_care_pct", "host_prem_waived_pp", "income_init", "index_cap",
    "index_m_elapsed_init", "index_month", "index_share2", "index_switch_m", "index_ytd_return_init", "issue_age",
    "issue_age2", "issue_month", "issue_year", "kapitalwahl_rate", "karenz_m", "karenz_m_left_init", "lives",
    "loan_pp_init", "loan_rate", "loan_rate_agreed", "loan_repay_rate", "lockin_pp_init", "lump_sum_m",
    "main_due_month", "manual_adj_pp_init", "nv_count_init", "nv_end_age", "nv_m", "nv_sum", "nv_sum_used_init",
    "occ_recheck_m", "other_annuity_pp", "overpaid_pp_init", "paid_up_annuity_pp_init", "paid_up_m_init",
    "paid_up_si_init", "pause_m_left", "pause_m_used_init", "payout_arrears_pp_init", "policy_term_m",
    "pols_gtd_init", "pols_if_init", "pool_gefoerdert_pp_init", "pool_ungefoerdert_pp_init", "prem_adj_factor",
    "prem_adj_m", "prem_charged_inst_level_pp", "prem_cum_pp_init", "prem_current_pp", "prem_deposit_pp_init",
    "prem_employer_share", "prem_end_age", "prem_gross_level_pp", "prem_rider_cum_pp_init", "prem_term_m",
    "premium_mth", "pup_m", "rating_add_permille", "rating_age_shift", "rating_end_m", "rating_factor",
    "rating_inc_factor", "rechnungszins", "recovery_m_init", "refund_base_pp_init", "refund_pct",
    "reinstate_count_init", "reinstate_m", "rente_mth", "repay_free_m", "res_claim_pp_init", "res_death_pp_init",
    "res_tariff_pp_init", "res_topup_pp_init", "ret_age", "ret_age_earliest", "ret_age_latest", "ret_month",
    "ret_shift_m", "rf_guar_pp", "rf_guar_share", "rf_int", "rider_prem_pp", "risk_bonus_pct", "risk_rider_sum",
    "runoff_m_init", "schedule_change_m", "single_premium", "slice_no", "smoker_change_m", "sockel_cum_pp_init",
    "sockel_pp_init", "stornoabzug_rate", "subsidy_pp_ann", "successor_switch_m", "suicide_clock_start_m",
    "sum_assured", "sum_current_init", "surplus_switch_m", "surplus_units_init", "surv_ann_pp_init",
    "survivor_rider_annuity", "survivor_share", "sv_at_paid_up_init", "tax_start_year", "teilkapital_share",
    "temp_uplift_m_left", "temp_uplift_share", "term_bonus_pp_init", "topup_amount", "topup_cum_pp_init",
    "topup_m", "transfer_in_amount", "transfer_in_guar_pp_init", "transfer_in_m", "transfer_in_pp_init",
    "transfer_out_m", "transition_annuity_m", "unit_price_guard_init", "unit_price_init", "units_guard_init",
    "va_m", "va_share", "waiver_from_grade", "wartezeit_m", "wd_amount", "wd_cum_pp_init", "wd_m",
    "wd_repay_amount", "wd_repay_m", "wiedereingliederung_m", "zulage_cum_pp_init", "zulage_delay_extra_m",
    "zulage_init_pp", "zuzahlung_end_m", "zuzahlung_pp",
})


def column_kind(name: str) -> str:
    """The kind of the column ``name`` of a model point in a model point table of DeltaRecon."""
    return "key" if name in KEYS else "date" if name in DATES else "number" if name in NUMBERS else "category"
