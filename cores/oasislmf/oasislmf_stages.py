"""The stages of the OasisLMF adapter: the test folders each computes, and the columns of their files.

The core ships its test cases as folders below ``validation/``. A test folder holds a small
portfolio as CSV files: the locations, the accounts with the terms of their policies and, where
there is reinsurance, the contracts and what each of them covers. The core computes the losses of
such a folder for one event that destroys a share of every insured value, the loss factor.

The lists below name the test folders of the first state of the development stretch,
``75b1b6bc260c21056d6d03cd0f0b5a0bd34b711b``. They are the same for every state. Every test folder
of that state stands in one of three places:

- ``STAGES``: 235 folders in nine stages, one stage per topic, split where folders with and without
  reinsurance meet, because only the former have ``loss_ri``;
- ``FAILING``: ten folders the core cannot compute at the first state, each with its reason;
- ``COPIES``: twelve folders whose input files are those of another folder, byte for byte. A folder
  that stands twice counts once.

A model point is one location of a test folder at one loss factor. Every folder is computed at the
factors of ``LOSS_FACTORS`` and at those its own ``loss_factors.csv`` names.

``INPUT_FILES`` are the files a call of the core sees, the only ones of a test folder: never the
expected values beside them. ``TABLES`` holds the columns of these files that the model point tables
give, with their kinds: every column that holds more than ``0`` in some folder of the stages at the first
state, except the free fields of the format (``Flexi...``) and a column without a name. These hold
labels of the tests and expected losses, so they are left out by name. Further 335 columns of the files
hold nothing but ``0`` in any of these folders and are not named here.

``DOMAIN.md`` beside this module describes the stages for a reader; a test holds the two together.
This module uses the standard library alone and imports nothing.
"""
from __future__ import annotations

from dataclasses import dataclass

TEST_FOLDERS = "validation"          # the folder of the repository that holds the test folders
LOSS_FACTORS = ("1.0", "0.1")        # of every test folder, as a model point id writes them
TIME_BASIS = "single_event"
PERIOD = 1                           # the index of the one period of a model point
UNIT = "currency of the folder"      # of every quantity
QUANTITIES = ("loss_gul", "loss_il", "loss_ri")  # loss_ri only in a stage with reinsurance
DIRECT_FILES = ("location.csv", "account.csv")              # every folder of a stage holds these
REINSURANCE_FILES = ("ri_info.csv", "ri_scope.csv")         # and these in a stage with reinsurance
FACTOR_FILE = "loss_factors.csv"                            # names further factors of its folder
INPUT_FILES = (*DIRECT_FILES, *REINSURANCE_FILES, FACTOR_FILE)
# The columns that name a location: with the test folder they are the key of a model point.
LOCATION_KEY = ("PortNumber", "AccNumber", "LocNumber")
MODEL_POINT_ID = "model_point_id"
FOLDER = "folder"


@dataclass(frozen=True)
class Stage:
    """One stage: its test folders, by their path below ``validation/``."""

    id: str
    folders: tuple[str, ...]
    reinsurance: bool

    @property
    def names(self) -> tuple[str, ...]:
        """The names of the quantities, in export order."""
        return QUANTITIES if self.reinsurance else QUANTITIES[:2]

    @property
    def quantities(self) -> list[tuple[str, str]]:
        return [(name, UNIT) for name in self.names]

    @property
    def required(self) -> tuple[str, ...]:
        """The files each folder of the stage needs for a run."""
        return (*DIRECT_FILES, *REINSURANCE_FILES) if self.reinsurance else DIRECT_FILES

    @property
    def tables(self) -> tuple[Table, ...]:
        """The input files whose rows the model point tables give."""
        return TABLES if self.reinsurance else TABLES[:2]


@dataclass(frozen=True)
class Table:
    """What the model point tables give of one input file, ``<name>.csv``. A row belongs to the model
    points that have its values in ``links``; these are its key columns. ``folder`` is the test folder,
    every other name a column of the file."""

    name: str
    links: tuple[str, ...]
    categories: tuple[str, ...]
    numbers: tuple[str, ...]
    left_out: tuple[str, ...] = ()  # hold values in the file, but labels of the tests and expected losses

    @property
    def columns(self) -> tuple[tuple[str, str], ...]:
        """Name and kind of each column, in the order of the model point table."""
        return (*((name, "key") for name in self.links), *((name, "category") for name in self.categories),
                *((name, "number") for name in self.numbers))


def _below(parent: str, names: str) -> tuple[str, ...]:
    """The folders ``names`` of the folder ``parent``."""
    return tuple(f"{parent}/{name}" for name in names.split())


STAGES = {stage.id: stage for stage in (
    Stage("oasislmf_insurance", ("insurance", *_below("insurance/units", """
        Q1_all Q2_all Q3_all Q4_56 Q4_all fm11 fm12 fm13 fm14 fm15 fm17 fm18 fm19 fm3 fm4 fm40 fm41 fm5 fm6
        fm7 fm8 fm9""")), reinsurance=False),
    Stage("oasislmf_insurance_conditions", _below("insurance_conditions", "sc1 sc4 sc5 sc6 sc7"), reinsurance=False),
    Stage("oasislmf_insurance_step", ("insurance_step", *_below("insurance_step/units", "fm54 fm55 fm57 fm58 fm59")),
          reinsurance=False),
    Stage("oasislmf_issues", _below("issues", "721 721_0 724 724_0 751 751_0"), reinsurance=True),
    Stage("oasislmf_issues_direct", ("issues/710",), reinsurance=False),
    Stage("oasislmf_reinsurance1", ("reinsurance1", "reinsurance1/issue", *_below("reinsurance1/units", """
        CX29_03 CX29_05 CX29_08 CX29_93 CX29_94 CX29_95 CX29_96 CX30_03 CX30_05 CX30_100 CX30_97 CX30_98
        CX30_99 CX31_101 CX31_102 CX31_103 CX31_104 CX32_105 CX32_106 CX32_107 CX32_108 CX33_109 CX33_110
        CX33_111 CX33_112 CX34_113 CX34_114 CX34_115 CX34_116 CX35_117 CX35_118 CX35_119 CX35_120 CX36_121
        CX36_122 CX36_123 CX36_124 FA37_02 FA37_125 FA37_126 FA37_127 FA38_128 FA38_129 FA38_130 FA39_131
        FA39_132 FA39_133 FA40_134 FA40_135 FA40_136 FA41_137 FA41_138 FA41_139 FA42_140 FA42_141 FA42_142
        FA43_143 FA43_144 FA43_145 FA44_146 FA44_147 FA44_148 PR13_41 PR13_42 PR13_43 PR13_44 PR14_45
        PR14_46 PR14_47 PR15_48 PR15_49 PR15_50 PR16_51 PR16_52 PR16_53 PR17_54 PR17_55 PR17_56 PR17_57
        PR18_58 PR18_59 PR18_60 PR19_61 PR19_62 PR19_63 PR20_64 PR20_65 PR20_66 PR21_67 PR21_68 PR21_69
        PR21_70 PR22_71 PR22_72 PR22_73 PR23_74 PR23_75 PR23_76 PR24_77 PR24_78 PR24_79 PR25_80 PR25_81
        PR25_82 PR25_83 PR26_84 PR26_85 PR26_86 PR27_87 PR27_88 PR27_89 PR28_90 PR28_91 PR28_92 QS05_13
        QS05_14 QS05_15 QS05_16 QS06_17 QS06_18 QS06_19 QS07_20 QS07_21 QS07_22 QS07_23 QS08_24 QS08_25
        QS08_26 QS09_27 QS09_28 QS09_29 QS09_30 QS10_31 QS10_32 QS10_33 QS11_34 QS11_35 QS11_36 QS11_37
        QS12_38 QS12_39 QS12_40 SS01_1 SS01_2 SS01_3 SS02_4 SS02_5 SS02_6 SS03_7 SS03_8 SS03_9 SS04_10
        SS04_11 SS04_12""")), reinsurance=True),
    Stage("oasislmf_reinsurance1_direct", ("reinsurance1/units/SS01_0",), reinsurance=False),
    Stage("oasislmf_reinsurance2", ("reinsurance2", *_below("reinsurance2/units", """
        xx32 xx38 xx39 xx42 xx43 xx45_A xx45_L xx45_P xx47 xx53 xxAcc1 xxAcc2 xxAcc3 xxAcc4""")), reinsurance=True),
    Stage("oasislmf_todo", _below("todo", """
        FA45_149 FA45_150 FA45_151 FA45_152 QS05 QS46_1 QS46_x6 QS47_x2 fm24 fm27 piwind10
        ri_multiple_cxl_at_different_inuring_levels ri_multiple_cxl_at_same_inuring_level
        ri_multiple_facs_same_inuring_level ri_single_QS ri_single_QS_with_location_level_risk_limits
        ri_single_cxl ri_single_loc_level_PR_all_risks ri_single_loc_level_PR_loc_filter
        ri_single_loc_level_fac ri_single_pol_level_fac ri_single_pol_level_fac_with_direct_layers"""),
          reinsurance=True),
)}

# The folders the core cannot compute at the first state, each with the reason. They belong to no stage.
FAILING = {
    "insurance/units/fm50": "a condition of the account table is missing",
    "insurance_conditions/sc2": "numbers with thousands separators",
    "insurance_conditions/sc3": "numbers with thousands separators",
    "insurance_conditions/sc8": "numbers with thousands separators",
    "insurance_conditions/sc9": "numbers with thousands separators",
    "insurance_conditions/sc10": "a key error while the terms are built",
    "insurance_conditions/sc11": "a condition of the account table is missing",
    "insurance_conditions/sc12": "no calculation rule for the terms",
    "insurance_conditions/sc13": "no calculation rule for the terms",
    "todo/big_reins": "a write past the end of an array in the first reinsurance step",
}

# The folders that repeat the input files of another folder of the first state.
COPIES = {f"reinsurance1/units/sc{number}": f"insurance_conditions/sc{number}" for number in range(2, 14)}

TABLES = (
    Table("location", (FOLDER, *LOCATION_KEY), categories=tuple("""
        CountryCode PostalCode GeogScheme1 GeogName1 GeogScheme2 GeogName2 OccupancyCode ConstructionCode
        LocCurrency LocPerilsCovered CondNumber LocPeril LocDedType1Building LocDedType3Contents LocDedType4BI
        LocDedType5PD LocDedType6All LocLimitType6All CorrelationGroup LocName AreaCode CondPriority LocGroup
        IsTenant BuildingID StreetAddress AreaName""".split()), numbers=tuple("""
        Latitude Longitude NumberOfBuildings BuildingTIV OtherTIV ContentsTIV BITIV LocDed1Building LocDed2Other
        LocDed3Contents LocDed4BI LocDed5PD LocDed6All LocMinDed6All LocLimit1Building LocLimit2Other
        LocLimit3Contents LocLimit4BI LocLimit5PD LocLimit6All YearBuilt NumberOfStoreys""".split()), left_out=(
        "FlexiLocUnit", "FlexiLocTestCase", "FlexiLocPolNumber", "FlexiLoc_TestCase",
        "FlexiLoc_ExpectedGrossLossDR100", "FlexiLoc_ExpectedNetLossDR100", "")),
    Table("account", (FOLDER, "PortNumber", "AccNumber"), categories=tuple("""
        PolNumber PolPerilsCovered AccCurrency LayerNumber PolPeril PolDedType6All PolLimitType6All AccPeril
        CondPeril CondName CondNumber CondPriority CondLimitType6All StepFunctionName StepTriggerType StepNumber
        PayOutType TriggerType""".split()), numbers=tuple("""
        LayerParticipation LayerLimit LayerAttachment PolDed6All PolMinDed6All PolMaxDed6All PolLimit6All
        AccLimit6All CondDed6All CondMinDed6All CondLimit6All DeductibleBuilding TriggerBuildingStart
        TriggerBuildingEnd PayOutBuildingStart PayOutLimitBuilding TriggerContentsStart TriggerContentsEnd
        PayOutContentsStart PayOutLimitContents TriggerBuildingContentsStart TriggerBuildingContentsEnd
        PayOutBuildingContentsStart PayOutLimitBuildingContents ExtraExpenseFactor ExtraExpenseLimit
        DebrisRemovalFactor""".split()), left_out=(
        "FlexiAccUnit", "FlexiAccTestCase", "FlexiAcc_TestCase", "FlexiLoc_TestCase")),
    # The reinsurance tables belong to their folder as a whole. In ri_scope an empty portfolio, account or
    # location stands for all of them, so these columns are categories, not keys.
    Table("ri_info", (FOLDER,), categories=tuple("""
        ReinsNumber ReinsLayerNumber ReinsName ReinsPeril ReinsPerilCode ReinsCurrency InuringPriority ReinsType
        AttachmentBasis ReinsInceptionDate ReinsExpiryDate UseReinsDates""".split()), numbers=tuple("""
        CededPercent RiskLimit RiskAttachment OccLimit OccAttachment PlacedPercent ReinstatementNumber
        ReinsPremium DeemedPercentPlaced ReinsFXrate TreatyShare""".split())),
    Table("ri_scope", (FOLDER,), categories=tuple("""
        ReinsNumber PortNumber AccNumber PolNumber LocNumber RiskLevel""".split()), numbers=("CededPercent",)),
)
