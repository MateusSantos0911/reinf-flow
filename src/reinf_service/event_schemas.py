from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Money = Annotated[Decimal, Field(ge=0, decimal_places=2, max_digits=14)]
Percentage = Annotated[Decimal, Field(ge=0, le=100, decimal_places=1, max_digits=4)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Contributor(StrictModel):
    registration_type: Literal[1, 2]
    registration_number: str = Field(min_length=8, max_length=14, pattern=r"^[0-9A-Z]+$")
    legal_nature: str | None = Field(default=None, pattern=r"^[0-9]{4}$")


class Establishment(StrictModel):
    registration_type: Literal[1, 2, 3]
    registration_number: str = Field(min_length=11, max_length=14, pattern=r"^[0-9A-Z]+$")


class EventIdentity(StrictModel):
    environment: Literal[1, 2] = 2
    period: str = Field(pattern=r"^20[1-9][0-9]-(0[1-9]|1[0-2])$")
    rectification: Literal[1, 2] = 1
    previous_receipt: str | None = Field(default=None, max_length=52)
    process_version: str = Field(default="reinf-service-0.1.0", min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_rectification_receipt(self):
        if self.rectification == 2 and not self.previous_receipt:
            raise ValueError("previous_receipt is required for a rectification")
        return self


class ClosureIdentity(StrictModel):
    environment: Literal[1, 2] = 2
    period: str = Field(pattern=r"^20[1-9][0-9]-(0[1-9]|1[0-2])$")
    process_version: str = Field(default="reinf-service-0.1.0", min_length=1, max_length=20)


class Dependent(StrictModel):
    cpf: str = Field(pattern=r"^[0-9]{11}$")
    relationship: Literal[1, 2, 3, 6, 9, 10, 11, 12, 99]
    description: str | None = Field(default=None, max_length=30)


class PensionBeneficiary(StrictModel):
    cpf: str = Field(pattern=r"^[0-9]{11}$")
    amount: Money


class Deduction(StrictModel):
    deduction_type: int = Field(ge=1, le=99)
    amount: Money
    has_entity_information: Literal["S", "N"] | None = None
    pension_entity_cnpj: str | None = Field(default=None, pattern=r"^[0-9A-Z]{14}$")
    sponsor_amount: Money | None = None
    pension_beneficiaries: list[PensionBeneficiary] = Field(default_factory=list, max_length=99)


class ExemptIncome(StrictModel):
    exemption_type: int = Field(ge=1, le=99)
    amount: Money
    description: str | None = Field(default=None, max_length=100)
    medical_report_date: date | None = None


class SuspendedDeduction(StrictModel):
    deduction_type: int = Field(ge=1, le=99)
    amount: Money | None = None
    pension_beneficiaries: list[PensionBeneficiary] = Field(default_factory=list, max_length=99)


class RetentionProcessPF(StrictModel):
    process_type: Literal[1, 2]
    process_number: str = Field(min_length=1, max_length=21, pattern=r"^[0-9]+$")
    suspension_code: str | None = Field(default=None, max_length=14, pattern=r"^[0-9]+$")
    not_withheld_amount: Money | None = None
    judicial_deposit_amount: Money | None = None
    current_year_compensation: Money | None = None
    prior_year_compensation: Money | None = None
    suspended_income_amount: Money | None = None
    suspended_deductions: list[SuspendedDeduction] = Field(default_factory=list, max_length=25)


class RetentionProcessPJ(StrictModel):
    process_type: Literal[1, 2]
    process_number: str = Field(min_length=1, max_length=21, pattern=r"^[0-9]+$")
    suspension_code: str | None = Field(default=None, max_length=14, pattern=r"^[0-9]+$")
    suspended_ir_base: Money | None = None
    ir_not_withheld: Money | None = None
    ir_judicial_deposit: Money | None = None
    suspended_csll_base: Money | None = None
    csll_not_withheld: Money | None = None
    csll_judicial_deposit: Money | None = None
    suspended_cofins_base: Money | None = None
    cofins_not_withheld: Money | None = None
    cofins_judicial_deposit: Money | None = None
    suspended_pis_pasep_base: Money | None = None
    pis_pasep_not_withheld: Money | None = None
    pis_pasep_judicial_deposit: Money | None = None


class Lawyer(StrictModel):
    registration_type: Literal[1, 2]
    registration_number: str = Field(min_length=11, max_length=14, pattern=r"^[0-9A-Z]+$")
    amount: Money | None = None


class CourtExpenses(StrictModel):
    court_costs_amount: Money
    lawyer_expenses_amount: Money
    lawyers: list[Lawyer] = Field(default_factory=list, max_length=99)


class JudicialProcess(StrictModel):
    process_number: str = Field(min_length=1, max_length=21)
    resource_origin: Literal[1, 2]
    resource_origin_cnpj: str | None = Field(default=None, pattern=r"^[0-9A-Z]{14}$")
    resource_origin_cpf: str | None = Field(default=None, pattern=r"^[0-9]{11}$")
    description: str | None = Field(default=None, max_length=50)
    court_expenses: CourtExpenses | None = None


class RRAInfo(StrictModel):
    process_type: Literal[1, 2, 3]
    process_number: str | None = Field(default=None, max_length=21)
    resource_origin: Literal[1, 2]
    description: str | None = Field(default=None, max_length=50)
    months: Annotated[Decimal, Field(gt=0, decimal_places=1, max_digits=5)]
    resource_origin_cnpj: str | None = Field(default=None, pattern=r"^[0-9A-Z]{14}$")
    resource_origin_cpf: str | None = Field(default=None, pattern=r"^[0-9]{11}$")
    court_expenses: CourtExpenses | None = None


class ForeignAddress(StrictModel):
    street: str | None = Field(default=None, max_length=80)
    number: str | None = Field(default=None, max_length=10)
    complement: str | None = Field(default=None, max_length=30)
    district: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=40)
    state: str | None = Field(default=None, max_length=40)
    postal_code: str | None = Field(default=None, max_length=12)
    phone: str | None = Field(default=None, pattern=r"^[0-9]{0,15}$")


class ForeignPayment(StrictModel):
    nif_indicator: Literal[1, 2, 3]
    beneficiary_nif: str | None = Field(default=None, max_length=30)
    payer_relationship: str | None = Field(default=None, pattern=r"^[0-9]{3}$")
    taxation_form: str = Field(pattern=r"^[0-9]{2}$")
    address: ForeignAddress | None = None


class HealthReimbursement(StrictModel):
    provider_registration_type: Literal[1, 2]
    provider_registration_number: str = Field(
        min_length=11, max_length=14, pattern=r"^[0-9A-Z]+$"
    )
    current_year_amount: Money | None = None
    prior_year_amount: Money | None = None


class HealthDependent(StrictModel):
    cpf: str = Field(pattern=r"^[0-9]{11}$")
    amount: Money
    reimbursements: list[HealthReimbursement] = Field(default_factory=list, max_length=99)


class HealthPlan(StrictModel):
    operator_cnpj: str = Field(pattern=r"^[0-9A-Z]{14}$")
    ans_registration: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    holder_amount: Money
    reimbursements: list[HealthReimbursement] = Field(default_factory=list, max_length=99)
    dependents: list[HealthDependent] = Field(default_factory=list, max_length=99)


class PaymentPF(StrictModel):
    payment_id: str | None = Field(default=None, max_length=60)
    nature_code: str = Field(pattern=r"^[0-9]{5}$")
    nature_observation: str | None = Field(default=None, max_length=200)
    payment_date: date
    payroll_competence: str | None = Field(
        default=None, pattern=r"^20[1-9][0-9](-(0[1-9]|1[0-2]))?$"
    )
    thirteenth_salary: Literal["S"] | None = None
    gross_amount: Money | None = None
    taxable_amount: Money | None = None
    income_tax_amount: Money | None = None
    fci_scp_indicator: Literal[1, 2] | None = None
    fci_scp_cnpj: str | None = Field(default=None, pattern=r"^[0-9A-Z]{14}$")
    scp_percentage: Percentage | None = None
    judicial_origin: bool | None = None
    foreign_residence_country: str | None = Field(default=None, pattern=r"^[0-9]{3}$")
    accounting_date: date | None = None
    observation: str | None = Field(default=None, max_length=200)
    deductions: list[Deduction] = Field(default_factory=list, max_length=25)
    exempt_income: list[ExemptIncome] = Field(default_factory=list, max_length=25)
    retention_processes: list[RetentionProcessPF] = Field(default_factory=list, max_length=50)
    rra: RRAInfo | None = None
    judicial_process: JudicialProcess | None = None
    foreign_payment: ForeignPayment | None = None

    @field_validator("income_tax_amount")
    @classmethod
    def require_tax_base(cls, value: Decimal | None, info):
        if value is not None and info.data.get("taxable_amount") is None:
            raise ValueError("taxable_amount is required when income_tax_amount is informed")
        return value


class PaymentPJ(StrictModel):
    payment_id: str | None = Field(default=None, max_length=60)
    nature_code: str = Field(pattern=r"^[0-9]{5}$")
    nature_observation: str | None = Field(default=None, max_length=200)
    payment_date: date
    gross_amount: Money | None = None
    fci_scp_indicator: Literal[1, 2] | None = None
    fci_scp_cnpj: str | None = Field(default=None, pattern=r"^[0-9A-Z]{14}$")
    scp_percentage: Percentage | None = None
    judicial_origin: bool | None = None
    foreign_residence_country: str | None = Field(default=None, pattern=r"^[0-9]{3}$")
    accounting_date: date | None = None
    observation: str | None = Field(default=None, max_length=200)
    income_tax_base: Money | None = None
    income_tax_amount: Money | None = None
    aggregated_tax_base: Money | None = None
    aggregated_tax_amount: Money | None = None
    csll_base: Money | None = None
    csll_amount: Money | None = None
    cofins_base: Money | None = None
    cofins_amount: Money | None = None
    pis_pasep_base: Money | None = None
    pis_pasep_amount: Money | None = None
    retention_processes: list[RetentionProcessPJ] = Field(default_factory=list, max_length=50)
    judicial_process: JudicialProcess | None = None
    foreign_payment: ForeignPayment | None = None


    @model_validator(mode="after")
    def require_foreign_relationship_for_pj(self):
        if self.foreign_payment and not self.foreign_payment.payer_relationship:
            raise ValueError("payer_relationship is required for an R-4020 foreign payment")
        return self


class R4010Request(StrictModel):
    external_id: str | None = Field(default=None, max_length=100)
    identity: EventIdentity
    contributor: Contributor
    establishment: Establishment
    beneficiary_cpf: str | None = Field(default=None, pattern=r"^[0-9]{11}$")
    beneficiary_name: str | None = Field(default=None, min_length=1, max_length=70)
    additional_event_id: str | None = Field(default=None, max_length=8)
    dependents: list[Dependent] = Field(default_factory=list, max_length=999)
    payments: list[PaymentPF] = Field(default_factory=list, max_length=999)
    health_plans: list[HealthPlan] = Field(default_factory=list, max_length=99)

    @model_validator(mode="after")
    def beneficiary_is_identified(self):
        if not self.beneficiary_cpf and not self.beneficiary_name:
            raise ValueError("beneficiary_cpf or beneficiary_name is required")
        if not self.payments and not self.health_plans:
            raise ValueError("at least one payment or health plan is required")
        return self


class R4020Request(StrictModel):
    external_id: str | None = Field(default=None, max_length=100)
    identity: EventIdentity
    contributor: Contributor
    establishment: Establishment
    beneficiary_cnpj: str | None = Field(
        default=None, min_length=14, max_length=14, pattern=r"^[0-9A-Z]{14}$"
    )
    beneficiary_name: str | None = Field(default=None, min_length=1, max_length=70)
    exempt_or_immune: Literal[2, 3] | None = None
    additional_event_id: str | None = Field(default=None, max_length=8)
    payments: list[PaymentPJ] = Field(min_length=1, max_length=999)

    @model_validator(mode="after")
    def beneficiary_is_identified(self):
        if not self.beneficiary_cnpj and not self.beneficiary_name:
            raise ValueError("beneficiary_cnpj or beneficiary_name is required")
        return self


class ResponsibleInformation(StrictModel):
    name: str = Field(min_length=1, max_length=70)
    cpf: str = Field(pattern=r"^[0-9]{11}$")
    phone: str | None = Field(default=None, max_length=13)
    email: str | None = Field(default=None, max_length=60)


RECEIPT_PATTERN = r"^[0-9]{1,18}-[0-9]{2}-[0-9]{4}-([0-9]{4}|[0-9]{6})-[0-9]{1,18}$"


class ExclusionInfo(StrictModel):
    event_type: Literal["R-2010", "R-2020", "R-4010", "R-4020"]
    receipt_number: str = Field(pattern=RECEIPT_PATTERN)


class R9000Request(StrictModel):
    """R-9000: exclusão de evento já aceito (perApur = identity.period)."""

    external_id: str | None = Field(default=None, max_length=100)
    identity: ClosureIdentity
    contributor: Contributor
    exclusion: ExclusionInfo


class R4099Request(StrictModel):
    external_id: str | None = Field(default=None, max_length=100)
    identity: ClosureIdentity
    contributor: Contributor
    responsible: ResponsibleInformation | None = None
    closing: bool = True
