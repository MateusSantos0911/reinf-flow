from __future__ import annotations

from collections import OrderedDict
from decimal import ROUND_DOWN, Decimal

from lxml import etree

from .event_schemas import (
    CourtExpenses,
    ForeignPayment,
    JudicialProcess,
    R4010Request,
    R4020Request,
    R4099Request,
    R9000Request,
)
from .xml_utils import R4010_NS, R4020_NS, child, money, qname, serialize_xml

R4099_NS = "http://www.reinf.esocial.gov.br/schemas/evt4099FechamentoDirf/v2_01_02"
R9000_NS = "http://www.reinf.esocial.gov.br/schemas/evtExclusao/v2_01_02"


def _decimal_one(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.1'), rounding=ROUND_DOWN):.1f}".replace(".", ",")


def _optional(parent, ns: str, tag: str, value, formatter=None) -> None:
    if value is None:
        return
    child(parent, ns, tag, formatter(value) if formatter else value)


def _identity(parent, ns: str, data) -> None:
    ide = child(parent, ns, "ideEvento")
    child(ide, ns, "indRetif", data.rectification)
    _optional(ide, ns, "nrRecibo", data.previous_receipt)
    child(ide, ns, "perApur", data.period)
    child(ide, ns, "tpAmb", data.environment)
    child(ide, ns, "procEmi", 1)
    child(ide, ns, "verProc", data.process_version)


def _contributor(parent, ns: str, data) -> None:
    ide = child(parent, ns, "ideContri")
    child(ide, ns, "tpInsc", data.registration_type)
    child(ide, ns, "nrInsc", data.registration_number)
    if data.legal_nature:
        complement = child(ide, ns, "infoComplContri")
        child(complement, ns, "natJur", data.legal_nature)


def _establishment(parent, ns: str, data):
    ide = child(parent, ns, "ideEstab")
    child(ide, ns, "tpInscEstab", data.registration_type)
    child(ide, ns, "nrInscEstab", data.registration_number)
    return ide


def _court_expenses(parent, ns: str, data: CourtExpenses) -> None:
    expenses = child(parent, ns, "despProcJud")
    child(expenses, ns, "vlrDespCustas", money(data.court_costs_amount))
    child(expenses, ns, "vlrDespAdvogados", money(data.lawyer_expenses_amount))
    for item in data.lawyers:
        lawyer = child(expenses, ns, "ideAdv")
        child(lawyer, ns, "tpInscAdv", item.registration_type)
        child(lawyer, ns, "nrInscAdv", item.registration_number)
        _optional(lawyer, ns, "vlrAdv", item.amount, money)


def _judicial_process(parent, ns: str, data: JudicialProcess) -> None:
    process = child(parent, ns, "infoProcJud")
    child(process, ns, "nrProc", data.process_number)
    child(process, ns, "indOrigRec", data.resource_origin)
    _optional(process, ns, "cnpjOrigRecurso", data.resource_origin_cnpj)
    _optional(process, ns, "cpfOrigRecurso", data.resource_origin_cpf)
    _optional(process, ns, "desc", data.description)
    if data.court_expenses:
        _court_expenses(process, ns, data.court_expenses)


def _foreign_payment(parent, ns: str, data: ForeignPayment, include_relationship: bool) -> None:
    foreign = child(parent, ns, "infoPgtoExt")
    child(foreign, ns, "indNIF", data.nif_indicator)
    _optional(foreign, ns, "nifBenef", data.beneficiary_nif)
    if include_relationship:
        child(foreign, ns, "relFontPg", data.payer_relationship)
    child(foreign, ns, "frmTribut", data.taxation_form)
    if data.address:
        address = child(foreign, ns, "endExt")
        mapping = [
            ("dscLograd", data.address.street),
            ("nrLograd", data.address.number),
            ("complem", data.address.complement),
            ("bairro", data.address.district),
            ("cidade", data.address.city),
            ("estado", data.address.state),
            ("codPostal", data.address.postal_code),
            ("telef", data.address.phone),
        ]
        for tag, value in mapping:
            _optional(address, ns, tag, value)


def _r4010_payment(info, payment) -> None:
    ns = R4010_NS
    child(info, ns, "dtFG", payment.payment_date.isoformat())
    _optional(info, ns, "compFP", payment.payroll_competence)
    _optional(info, ns, "indDecTerc", payment.thirteenth_salary)
    _optional(info, ns, "vlrRendBruto", payment.gross_amount, money)
    _optional(info, ns, "vlrRendTrib", payment.taxable_amount, money)
    _optional(info, ns, "vlrIR", payment.income_tax_amount, money)
    if payment.rra:
        child(info, ns, "indRRA", "S")
    _optional(info, ns, "indFciScp", payment.fci_scp_indicator)
    _optional(info, ns, "nrInscFciScp", payment.fci_scp_cnpj)
    _optional(info, ns, "percSCP", payment.scp_percentage, _decimal_one)
    if payment.judicial_origin is not None:
        child(info, ns, "indJud", "S" if payment.judicial_origin else "N")
    _optional(info, ns, "paisResidExt", payment.foreign_residence_country)
    _optional(info, ns, "dtEscrCont", payment.accounting_date, lambda value: value.isoformat())
    _optional(info, ns, "observ", payment.observation)

    for item in payment.deductions:
        deduction = child(info, ns, "detDed")
        child(deduction, ns, "indTpDeducao", item.deduction_type)
        child(deduction, ns, "vlrDeducao", money(item.amount))
        _optional(deduction, ns, "infoEntid", item.has_entity_information)
        _optional(deduction, ns, "nrInscPrevComp", item.pension_entity_cnpj)
        _optional(deduction, ns, "vlrPatrocFunp", item.sponsor_amount, money)
        for pension in item.pension_beneficiaries:
            beneficiary = child(deduction, ns, "benefPen")
            child(beneficiary, ns, "cpfDep", pension.cpf)
            child(beneficiary, ns, "vlrDepen", money(pension.amount))

    for item in payment.exempt_income:
        exempt = child(info, ns, "rendIsento")
        child(exempt, ns, "tpIsencao", item.exemption_type)
        child(exempt, ns, "vlrIsento", money(item.amount))
        _optional(exempt, ns, "descRendimento", item.description)
        _optional(exempt, ns, "dtLaudo", item.medical_report_date, lambda value: value.isoformat())

    for item in payment.retention_processes:
        process = child(info, ns, "infoProcRet")
        child(process, ns, "tpProcRet", item.process_type)
        child(process, ns, "nrProcRet", item.process_number)
        _optional(process, ns, "codSusp", item.suspension_code)
        _optional(process, ns, "vlrNRetido", item.not_withheld_amount, money)
        _optional(process, ns, "vlrDepJud", item.judicial_deposit_amount, money)
        _optional(process, ns, "vlrCmpAnoCal", item.current_year_compensation, money)
        _optional(process, ns, "vlrCmpAnoAnt", item.prior_year_compensation, money)
        _optional(process, ns, "vlrRendSusp", item.suspended_income_amount, money)
        for suspended_item in item.suspended_deductions:
            deduction = child(process, ns, "dedSusp")
            child(deduction, ns, "indTpDeducao", suspended_item.deduction_type)
            _optional(deduction, ns, "vlrDedSusp", suspended_item.amount, money)
            for pension in suspended_item.pension_beneficiaries:
                beneficiary = child(deduction, ns, "benefPen")
                child(beneficiary, ns, "cpfDep", pension.cpf)
                child(beneficiary, ns, "vlrDepenSusp", money(pension.amount))

    if payment.rra:
        rra = child(info, ns, "infoRRA")
        child(rra, ns, "tpProcRRA", payment.rra.process_type)
        _optional(rra, ns, "nrProcRRA", payment.rra.process_number)
        child(rra, ns, "indOrigRec", payment.rra.resource_origin)
        _optional(rra, ns, "descRRA", payment.rra.description)
        child(rra, ns, "qtdMesesRRA", _decimal_one(payment.rra.months))
        _optional(rra, ns, "cnpjOrigRecurso", payment.rra.resource_origin_cnpj)
        _optional(rra, ns, "cpfOrigRecurso", payment.rra.resource_origin_cpf)
        if payment.rra.court_expenses:
            _court_expenses(rra, ns, payment.rra.court_expenses)

    if payment.judicial_process:
        _judicial_process(info, ns, payment.judicial_process)
    if payment.foreign_payment:
        _foreign_payment(info, ns, payment.foreign_payment, include_relationship=False)


def build_r4010(data: R4010Request, event_xml_id: str) -> bytes:
    root = etree.Element(qname(R4010_NS, "Reinf"), nsmap={None: R4010_NS})
    event = child(root, R4010_NS, "evtRetPF")
    event.set("id", event_xml_id)
    _identity(event, R4010_NS, data.identity)
    _contributor(event, R4010_NS, data.contributor)
    establishment = _establishment(event, R4010_NS, data.establishment)
    beneficiary = child(establishment, R4010_NS, "ideBenef")
    _optional(beneficiary, R4010_NS, "cpfBenef", data.beneficiary_cpf)
    _optional(beneficiary, R4010_NS, "nmBenef", data.beneficiary_name)
    _optional(beneficiary, R4010_NS, "ideEvtAdic", data.additional_event_id)

    for item in data.dependents:
        dependent = child(beneficiary, R4010_NS, "ideDep")
        child(dependent, R4010_NS, "cpfDep", item.cpf)
        child(dependent, R4010_NS, "relDep", item.relationship)
        _optional(dependent, R4010_NS, "descrDep", item.description)

    grouped = OrderedDict()
    for payment in data.payments:
        grouped.setdefault(payment.nature_code, []).append(payment)
    for nature_code, payments in grouped.items():
        payment_group = child(beneficiary, R4010_NS, "idePgto")
        child(payment_group, R4010_NS, "natRend", nature_code)
        nature_observation = next(
            (item.nature_observation for item in payments if item.nature_observation), None
        )
        _optional(payment_group, R4010_NS, "observ", nature_observation)
        for payment in payments:
            info = child(payment_group, R4010_NS, "infoPgto")
            _r4010_payment(info, payment)

    for item in data.health_plans:
        plan = child(beneficiary, R4010_NS, "ideOpSaude")
        child(plan, R4010_NS, "nrInsc", item.operator_cnpj)
        _optional(plan, R4010_NS, "regANS", item.ans_registration)
        child(plan, R4010_NS, "vlrSaude", money(item.holder_amount))
        for reimbursement_item in item.reimbursements:
            reimbursement = child(plan, R4010_NS, "infoReemb")
            child(reimbursement, R4010_NS, "tpInsc", reimbursement_item.provider_registration_type)
            child(reimbursement, R4010_NS, "nrInsc", reimbursement_item.provider_registration_number)
            _optional(reimbursement, R4010_NS, "vlrReemb", reimbursement_item.current_year_amount, money)
            _optional(reimbursement, R4010_NS, "vlrReembAnt", reimbursement_item.prior_year_amount, money)
        for dependent_item in item.dependents:
            dependent = child(plan, R4010_NS, "infoDependPl")
            child(dependent, R4010_NS, "cpfDep", dependent_item.cpf)
            child(dependent, R4010_NS, "vlrSaude", money(dependent_item.amount))
            for reimbursement_item in dependent_item.reimbursements:
                reimbursement = child(dependent, R4010_NS, "infoReembDep")
                child(reimbursement, R4010_NS, "tpInsc", reimbursement_item.provider_registration_type)
                child(reimbursement, R4010_NS, "nrInsc", reimbursement_item.provider_registration_number)
                _optional(reimbursement, R4010_NS, "vlrReemb", reimbursement_item.current_year_amount, money)
                _optional(reimbursement, R4010_NS, "vlrReembAnt", reimbursement_item.prior_year_amount, money)
    return serialize_xml(root)


def _r4020_payment(info, payment) -> None:
    ns = R4020_NS
    child(info, ns, "dtFG", payment.payment_date.isoformat())
    _optional(info, ns, "vlrBruto", payment.gross_amount, money)
    _optional(info, ns, "indFciScp", payment.fci_scp_indicator)
    _optional(info, ns, "nrInscFciScp", payment.fci_scp_cnpj)
    _optional(info, ns, "percSCP", payment.scp_percentage, _decimal_one)
    if payment.judicial_origin is not None:
        child(info, ns, "indJud", "S" if payment.judicial_origin else "N")
    _optional(info, ns, "paisResidExt", payment.foreign_residence_country)
    _optional(info, ns, "dtEscrCont", payment.accounting_date, lambda value: value.isoformat())
    _optional(info, ns, "observ", payment.observation)

    values = [
        ("vlrBaseIR", payment.income_tax_base),
        ("vlrIR", payment.income_tax_amount),
        ("vlrBaseAgreg", payment.aggregated_tax_base),
        ("vlrAgreg", payment.aggregated_tax_amount),
        ("vlrBaseCSLL", payment.csll_base),
        ("vlrCSLL", payment.csll_amount),
        ("vlrBaseCofins", payment.cofins_base),
        ("vlrCofins", payment.cofins_amount),
        ("vlrBasePP", payment.pis_pasep_base),
        ("vlrPP", payment.pis_pasep_amount),
    ]
    if any(value is not None for _, value in values):
        retentions = child(info, ns, "retencoes")
        for tag, value in values:
            _optional(retentions, ns, tag, value, money)

    process_mapping = [
        ("vlrBaseSuspIR", "suspended_ir_base"),
        ("vlrNIR", "ir_not_withheld"),
        ("vlrDepIR", "ir_judicial_deposit"),
        ("vlrBaseSuspCSLL", "suspended_csll_base"),
        ("vlrNCSLL", "csll_not_withheld"),
        ("vlrDepCSLL", "csll_judicial_deposit"),
        ("vlrBaseSuspCofins", "suspended_cofins_base"),
        ("vlrNCofins", "cofins_not_withheld"),
        ("vlrDepCofins", "cofins_judicial_deposit"),
        ("vlrBaseSuspPP", "suspended_pis_pasep_base"),
        ("vlrNPP", "pis_pasep_not_withheld"),
        ("vlrDepPP", "pis_pasep_judicial_deposit"),
    ]
    for item in payment.retention_processes:
        process = child(info, ns, "infoProcRet")
        child(process, ns, "tpProcRet", item.process_type)
        child(process, ns, "nrProcRet", item.process_number)
        _optional(process, ns, "codSusp", item.suspension_code)
        for tag, attribute in process_mapping:
            _optional(process, ns, tag, getattr(item, attribute), money)
    if payment.judicial_process:
        _judicial_process(info, ns, payment.judicial_process)
    if payment.foreign_payment:
        _foreign_payment(info, ns, payment.foreign_payment, include_relationship=True)


def build_r4020(data: R4020Request, event_xml_id: str) -> bytes:
    root = etree.Element(qname(R4020_NS, "Reinf"), nsmap={None: R4020_NS})
    event = child(root, R4020_NS, "evtRetPJ")
    event.set("id", event_xml_id)
    _identity(event, R4020_NS, data.identity)
    _contributor(event, R4020_NS, data.contributor)
    establishment = _establishment(event, R4020_NS, data.establishment)
    beneficiary = child(establishment, R4020_NS, "ideBenef")
    _optional(beneficiary, R4020_NS, "cnpjBenef", data.beneficiary_cnpj)
    _optional(beneficiary, R4020_NS, "nmBenef", data.beneficiary_name)
    _optional(beneficiary, R4020_NS, "isenImun", data.exempt_or_immune)
    _optional(beneficiary, R4020_NS, "ideEvtAdic", data.additional_event_id)

    grouped = OrderedDict()
    for payment in data.payments:
        grouped.setdefault(payment.nature_code, []).append(payment)
    for nature_code, payments in grouped.items():
        payment_group = child(beneficiary, R4020_NS, "idePgto")
        child(payment_group, R4020_NS, "natRend", nature_code)
        nature_observation = next(
            (item.nature_observation for item in payments if item.nature_observation), None
        )
        _optional(payment_group, R4020_NS, "observ", nature_observation)
        for payment in payments:
            info = child(payment_group, R4020_NS, "infoPgto")
            _r4020_payment(info, payment)
    return serialize_xml(root)


def build_r4099(data: R4099Request, event_xml_id: str) -> bytes:
    root = etree.Element(qname(R4099_NS, "Reinf"), nsmap={None: R4099_NS})
    event = child(root, R4099_NS, "evtFech")
    event.set("id", event_xml_id)
    identity = child(event, R4099_NS, "ideEvento")
    child(identity, R4099_NS, "perApur", data.identity.period)
    child(identity, R4099_NS, "tpAmb", data.identity.environment)
    child(identity, R4099_NS, "procEmi", 1)
    child(identity, R4099_NS, "verProc", data.identity.process_version)
    contributor = child(event, R4099_NS, "ideContri")
    child(contributor, R4099_NS, "tpInsc", data.contributor.registration_type)
    child(contributor, R4099_NS, "nrInsc", data.contributor.registration_number)
    if data.responsible:
        responsible = child(event, R4099_NS, "ideRespInf")
        child(responsible, R4099_NS, "nmResp", data.responsible.name)
        child(responsible, R4099_NS, "cpfResp", data.responsible.cpf)
        _optional(responsible, R4099_NS, "telefone", data.responsible.phone)
        _optional(responsible, R4099_NS, "email", data.responsible.email)
    closing = child(event, R4099_NS, "infoFech")
    # Manual do Usuário EFD-Reinf 2.1.2.1: 0 = fechamento; 1 = reabertura.
    child(closing, R4099_NS, "fechRet", 0 if data.closing else 1)
    return serialize_xml(root)


def build_r9000(data: R9000Request, event_xml_id: str) -> bytes:
    root = etree.Element(qname(R9000_NS, "Reinf"), nsmap={None: R9000_NS})
    event = child(root, R9000_NS, "evtExclusao")
    event.set("id", event_xml_id)
    identity = child(event, R9000_NS, "ideEvento")
    child(identity, R9000_NS, "tpAmb", data.identity.environment)
    child(identity, R9000_NS, "procEmi", 1)
    child(identity, R9000_NS, "verProc", data.identity.process_version)
    contributor = child(event, R9000_NS, "ideContri")
    child(contributor, R9000_NS, "tpInsc", data.contributor.registration_type)
    child(contributor, R9000_NS, "nrInsc", data.contributor.registration_number)
    info = child(event, R9000_NS, "infoExclusao")
    child(info, R9000_NS, "tpEvento", data.exclusion.event_type)
    child(info, R9000_NS, "nrRecEvt", data.exclusion.receipt_number)
    child(info, R9000_NS, "perApur", data.identity.period)
    return serialize_xml(root)
