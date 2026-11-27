"""R-2010 (serviços tomados) e R-2020 (serviços prestados): retenção de contribuição previdenciária.

Os dois eventos têm a mesma estrutura de notas fiscais. Os totais do grupo (vlrTotalBruto,
vlrTotalBaseRet etc.) são calculados a partir das notas, para não haver divergência.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from lxml import etree
from pydantic import Field, model_validator

from .event_schemas import Contributor, EventIdentity, Money, StrictModel
from .xml_utils import child, money, qname, serialize_xml

R2010_NS = "http://www.reinf.esocial.gov.br/schemas/evtTomadorServicos/v2_01_02"
R2020_NS = "http://www.reinf.esocial.gov.br/schemas/evtPrestadorServicos/v2_01_02"


class ServiceType(StrictModel):
    service_type: str = Field(pattern=r"^[0-9]{9}$")  # Tabela 06
    base_amount: Money
    retention_amount: Money
    subcontract_retention: Money | None = None
    main_not_withheld: Money | None = None
    services_15: Money | None = None
    services_20: Money | None = None
    services_25: Money | None = None
    additional_amount: Money | None = None
    additional_not_withheld: Money | None = None


class Invoice(StrictModel):
    series: str = Field(min_length=1, max_length=5)
    number: str = Field(min_length=1, max_length=15)
    issue_date: date
    gross_amount: Money
    observation: str | None = Field(default=None, max_length=250)
    services: list[ServiceType] = Field(min_length=1, max_length=9)


class RetentionProcess(StrictModel):
    process_type: Literal[1, 2]
    process_number: str = Field(pattern=r"^[0-9]{1,21}$")
    suspension_code: str | None = Field(default=None, pattern=r"^[0-9]{1,14}$")
    amount: Money


class ServiceEstablishment(StrictModel):
    registration_type: Literal[1, 4]  # 1 = CNPJ, 4 = CNO (obra)
    registration_number: str = Field(pattern=r"^([0-9]{12}|[0-9A-Z]{14})$")


class _ServiceEvent(StrictModel):
    external_id: str | None = Field(default=None, max_length=100)
    identity: EventIdentity
    contributor: Contributor
    works_indicator: Literal[0, 1, 2] = 0  # indObra
    invoices: list[Invoice] = Field(min_length=1)
    main_processes: list[RetentionProcess] = Field(default_factory=list, max_length=50)
    additional_processes: list[RetentionProcess] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _check(self):
        if self.identity.rectification == 2 and not self.identity.previous_receipt:
            raise ValueError("retificação exige o número do recibo anterior")
        for invoice in self.invoices:
            if invoice.issue_date.strftime("%Y-%m") != self.identity.period:
                raise ValueError(
                    f"nota {invoice.series}/{invoice.number}: data de emissão fora da competência"
                )
        # NT EFD-Reinf 05/2026: a partir de 09/2026 só o saldo (retido - não retido) vai à
        # DCTFWeb. O valor não retido por processo não pode passar do valor da retenção.
        services = [service for invoice in self.invoices for service in invoice.services]
        retention = _sum(item.retention_amount for item in services)
        not_withheld = _sum(item.amount for item in self.main_processes)
        if not_withheld > retention:
            raise ValueError(
                f"valor não retido por processos ({money(not_withheld)}) maior que a retenção "
                f"principal ({money(retention)})"
            )
        additional = _sum(item.additional_amount for item in services)
        additional_not_withheld = _sum(item.amount for item in self.additional_processes)
        if additional_not_withheld > additional:
            raise ValueError(
                f"valor adicional não retido por processos ({money(additional_not_withheld)}) "
                f"maior que a retenção adicional ({money(additional)})"
            )
        return self


class R2010Request(_ServiceEvent):
    """Serviços tomados mediante cessão de mão de obra ou empreitada (lado do tomador)."""

    establishment: ServiceEstablishment
    provider_cnpj: str = Field(pattern=r"^[0-9A-Z]{14}$")
    cprb: Literal[0, 1] = 0  # indCPRB: prestador contribui sobre a receita bruta?


class R2020Request(_ServiceEvent):
    """Serviços prestados mediante cessão de mão de obra ou empreitada (lado do prestador)."""

    establishment_cnpj: str = Field(pattern=r"^[0-9A-Z]{14}$")
    taker: ServiceEstablishment

    @model_validator(mode="after")
    def _contributor_is_company(self):
        if self.contributor.registration_type != 1:
            raise ValueError("no R-2020 o contribuinte precisa ser pessoa jurídica (CNPJ)")
        return self


def _sum(values) -> Decimal:
    return sum((value for value in values if value is not None), Decimal(0))


def _optional_money(parent, ns: str, tag: str, value: Decimal | None) -> None:
    if value is not None:
        child(parent, ns, tag, money(value))


def _totals(parent, ns: str, data: _ServiceEvent, with_cprb: bool, cprb: int = 0) -> None:
    services = [service for invoice in data.invoices for service in invoice.services]
    child(parent, ns, "vlrTotalBruto", money(_sum(invoice.gross_amount for invoice in data.invoices)))
    child(parent, ns, "vlrTotalBaseRet", money(_sum(item.base_amount for item in services)))
    child(parent, ns, "vlrTotalRetPrinc", money(_sum(item.retention_amount for item in services)))
    additional = [item.additional_amount for item in services if item.additional_amount is not None]
    if additional:
        child(parent, ns, "vlrTotalRetAdic", money(_sum(additional)))
    if data.main_processes:
        child(parent, ns, "vlrTotalNRetPrinc", money(_sum(p.amount for p in data.main_processes)))
    if data.additional_processes:
        child(parent, ns, "vlrTotalNRetAdic", money(_sum(p.amount for p in data.additional_processes)))
    if with_cprb:
        child(parent, ns, "indCPRB", cprb)


def _invoices_and_processes(parent, ns: str, data: _ServiceEvent) -> None:
    for invoice in data.invoices:
        node = child(parent, ns, "nfs")
        child(node, ns, "serie", invoice.series)
        child(node, ns, "numDocto", invoice.number)
        child(node, ns, "dtEmissaoNF", invoice.issue_date.isoformat())
        child(node, ns, "vlrBruto", money(invoice.gross_amount))
        if invoice.observation:
            child(node, ns, "obs", invoice.observation)
        for service in invoice.services:
            item = child(node, ns, "infoTpServ")
            child(item, ns, "tpServico", service.service_type)
            child(item, ns, "vlrBaseRet", money(service.base_amount))
            child(item, ns, "vlrRetencao", money(service.retention_amount))
            _optional_money(item, ns, "vlrRetSub", service.subcontract_retention)
            _optional_money(item, ns, "vlrNRetPrinc", service.main_not_withheld)
            _optional_money(item, ns, "vlrServicos15", service.services_15)
            _optional_money(item, ns, "vlrServicos20", service.services_20)
            _optional_money(item, ns, "vlrServicos25", service.services_25)
            _optional_money(item, ns, "vlrAdicional", service.additional_amount)
            _optional_money(item, ns, "vlrNRetAdic", service.additional_not_withheld)
    for process in data.main_processes:
        node = child(parent, ns, "infoProcRetPr")
        child(node, ns, "tpProcRetPrinc", process.process_type)
        child(node, ns, "nrProcRetPrinc", process.process_number)
        if process.suspension_code:
            child(node, ns, "codSuspPrinc", process.suspension_code)
        child(node, ns, "valorPrinc", money(process.amount))
    for process in data.additional_processes:
        node = child(parent, ns, "infoProcRetAd")
        child(node, ns, "tpProcRetAdic", process.process_type)
        child(node, ns, "nrProcRetAdic", process.process_number)
        if process.suspension_code:
            child(node, ns, "codSuspAdic", process.suspension_code)
        child(node, ns, "valorAdic", money(process.amount))


def _header(event, ns: str, data: _ServiceEvent) -> None:
    ide = child(event, ns, "ideEvento")
    child(ide, ns, "indRetif", data.identity.rectification)
    if data.identity.previous_receipt:
        child(ide, ns, "nrRecibo", data.identity.previous_receipt)
    child(ide, ns, "perApur", data.identity.period)
    child(ide, ns, "tpAmb", data.identity.environment)
    child(ide, ns, "procEmi", 1)
    child(ide, ns, "verProc", data.identity.process_version)
    contributor = child(event, ns, "ideContri")
    child(contributor, ns, "tpInsc", data.contributor.registration_type)
    child(contributor, ns, "nrInsc", data.contributor.registration_number)


def build_r2010(data: R2010Request, event_xml_id: str) -> bytes:
    ns = R2010_NS
    root = etree.Element(qname(ns, "Reinf"), nsmap={None: ns})
    event = child(root, ns, "evtServTom")
    event.set("id", event_xml_id)
    _header(event, ns, data)
    info = child(event, ns, "infoServTom")
    establishment = child(info, ns, "ideEstabObra")
    child(establishment, ns, "tpInscEstab", data.establishment.registration_type)
    child(establishment, ns, "nrInscEstab", data.establishment.registration_number)
    child(establishment, ns, "indObra", data.works_indicator)
    provider = child(establishment, ns, "idePrestServ")
    child(provider, ns, "cnpjPrestador", data.provider_cnpj)
    _totals(provider, ns, data, with_cprb=True, cprb=data.cprb)
    _invoices_and_processes(provider, ns, data)
    return serialize_xml(root)


def build_r2020(data: R2020Request, event_xml_id: str) -> bytes:
    ns = R2020_NS
    root = etree.Element(qname(ns, "Reinf"), nsmap={None: ns})
    event = child(root, ns, "evtServPrest")
    event.set("id", event_xml_id)
    _header(event, ns, data)
    info = child(event, ns, "infoServPrest")
    establishment = child(info, ns, "ideEstabPrest")
    child(establishment, ns, "tpInscEstabPrest", 1)
    child(establishment, ns, "nrInscEstabPrest", data.establishment_cnpj)
    taker = child(establishment, ns, "ideTomador")
    child(taker, ns, "tpInscTomador", data.taker.registration_type)
    child(taker, ns, "nrInscTomador", data.taker.registration_number)
    child(taker, ns, "indObra", data.works_indicator)
    _totals(taker, ns, data, with_cprb=False)
    _invoices_and_processes(taker, ns, data)
    return serialize_xml(root)
