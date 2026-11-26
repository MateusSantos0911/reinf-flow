from __future__ import annotations

from datetime import date
from typing import Literal

from lxml import etree
from pydantic import Field, model_validator

from .event_schemas import ClosureIdentity, Contributor, StrictModel
from .xml_utils import child, qname, serialize_xml

R1000_NS = "http://www.reinf.esocial.gov.br/schemas/evtInfoContribuinte/v2_01_02"


class ValidityPeriod(StrictModel):
    start: str = Field(pattern=r"^20[1-9][0-9]-(0[1-9]|1[0-2])$")
    end: str | None = Field(default=None, pattern=r"^20[1-9][0-9]-(0[1-9]|1[0-2])$")

    @model_validator(mode="after")
    def validate_order(self):
        if self.end and self.end < self.start:
            raise ValueError("validity end cannot be earlier than validity start")
        return self


class R1000Contact(StrictModel):
    name: str = Field(min_length=1, max_length=70)
    cpf: str = Field(pattern=r"^[0-9]{11}$")
    landline: str | None = Field(default=None, pattern=r"^[0-9]{10,13}$")
    mobile: str | None = Field(default=None, pattern=r"^[0-9]{10,13}$")
    email: str | None = Field(default=None, max_length=60)

    @model_validator(mode="after")
    def require_phone(self):
        if not self.landline and not self.mobile:
            raise ValueError("landline or mobile is required for the R-1000 contact")
        return self


class SoftwareHouse(StrictModel):
    cnpj: str = Field(pattern=r"^[0-9A-Z]{14}$")
    corporate_name: str = Field(min_length=1, max_length=115)
    contact_name: str = Field(min_length=1, max_length=70)
    phone: str | None = Field(default=None, pattern=r"^[0-9]{10,13}$")
    email: str | None = Field(default=None, max_length=60)


class EFRInformation(StrictModel):
    is_efr: Literal["S", "N"]
    efr_cnpj: str | None = Field(default=None, pattern=r"^[0-9A-Z]{14}$")

    @model_validator(mode="after")
    def require_efr_cnpj(self):
        if self.is_efr == "N" and not self.efr_cnpj:
            raise ValueError("efr_cnpj is required when is_efr is N")
        if self.is_efr == "S" and self.efr_cnpj:
            raise ValueError("efr_cnpj must not be informed when is_efr is S")
        return self


class R1000Registration(StrictModel):
    tax_classification: Literal[
        "01", "02", "03", "04", "06", "07", "08", "09", "10", "11",
        "13", "14", "21", "22", "60", "70", "80", "85", "99",
    ]
    accounting_required: Literal[0, 1]
    payroll_tax_exemption: Literal[0, 1]
    international_fine_exemption: Literal[0, 1]
    legal_entity_situation: Literal[0, 1, 2, 3, 4] | None = None
    union_entity: Literal[0, 1] | None = None
    profit_transformation_date: date | None = None
    death_date: date | None = None
    irrf_belonging: Literal["S"] | None = None
    contact: R1000Contact
    software_houses: list[SoftwareHouse] = Field(default_factory=list, max_length=99)
    efr: EFRInformation | None = None

    @model_validator(mode="after")
    def validate_indicators(self):
        if self.payroll_tax_exemption == 1 and self.tax_classification not in {"02", "03", "99"}:
            raise ValueError(
                "payroll_tax_exemption=1 is only valid for tax classification 02, 03 or 99"
            )
        if self.international_fine_exemption == 1 and self.tax_classification != "60":
            raise ValueError(
                "international_fine_exemption=1 is only valid for tax classification 60"
            )
        return self


class R1000Request(StrictModel):
    external_id: str | None = Field(default=None, max_length=100)
    identity: ClosureIdentity
    contributor: Contributor
    operation: Literal["inclusion", "alteration", "deletion"] = "inclusion"
    validity: ValidityPeriod
    registration: R1000Registration | None = None
    new_validity: ValidityPeriod | None = None

    @model_validator(mode="after")
    def validate_r1000(self):
        number = self.contributor.registration_number
        if self.contributor.registration_type == 1 and len(number) not in {8, 14}:
            raise ValueError(
                "R-1000 CNPJ must use the 8-character root or the full 14-character number"
            )
        if self.contributor.registration_type == 2 and len(number) != 11:
            raise ValueError("R-1000 CPF must have 11 digits")
        if self.identity.period != self.validity.start:
            raise ValueError("identity.period must be equal to validity.start")
        if self.operation == "deletion":
            if self.registration is not None or self.new_validity is not None:
                raise ValueError("deletion only accepts the existing validity period")
            return self
        if self.registration is None:
            raise ValueError("registration is required for inclusion or alteration")
        if self.operation == "inclusion" and self.new_validity is not None:
            raise ValueError("new_validity is only accepted for alteration")
        classification = self.registration.tax_classification
        efr_natures = {"1015", "1023", "1031", "1040", "1058", "1066", "1074", "1082", "1163", "1171", "1180", "1317", "1325", "1333"}
        legal_nature = self.contributor.legal_nature
        if classification == "85" and not legal_nature:
            raise ValueError("legal_nature is required for tax classification 85")
        if legal_nature == "1023" and len(number) != 8:
            raise ValueError("legal nature 1023 must use the 8-character CNPJ root")
        if legal_nature in efr_natures and self.registration.efr is None:
            raise ValueError("efr is required for the informed legal nature")
        if legal_nature and legal_nature not in efr_natures and self.registration.efr is not None:
            raise ValueError("efr must not be informed for this legal nature")
        if self.contributor.registration_type == 2:
            if classification not in {"21", "22"}:
                raise ValueError("CPF contributors must use tax classification 21 or 22")
            if self.registration.legal_entity_situation is not None:
                raise ValueError("legal_entity_situation is exclusive to CNPJ contributors")
        else:
            if classification in {"21", "22"}:
                raise ValueError("tax classification 21 or 22 is exclusive to CPF contributors")
            if self.registration.legal_entity_situation is None:
                raise ValueError("legal_entity_situation is required for CNPJ contributors")
            if self.registration.death_date is not None:
                raise ValueError("death_date is exclusive to CPF contributors")
        return self


def _optional(parent, tag: str, value, formatter=None) -> None:
    if value is not None:
        child(parent, R1000_NS, tag, formatter(value) if formatter else value)


def _period(parent, data: ValidityPeriod) -> None:
    period = child(parent, R1000_NS, "idePeriodo")
    child(period, R1000_NS, "iniValid", data.start)
    _optional(period, "fimValid", data.end)


def _registration(parent, data: R1000Registration) -> None:
    registration = child(parent, R1000_NS, "infoCadastro")
    child(registration, R1000_NS, "classTrib", data.tax_classification)
    child(registration, R1000_NS, "indEscrituracao", data.accounting_required)
    child(registration, R1000_NS, "indDesoneracao", data.payroll_tax_exemption)
    child(registration, R1000_NS, "indAcordoIsenMulta", data.international_fine_exemption)
    _optional(registration, "indSitPJ", data.legal_entity_situation)
    _optional(registration, "indUniao", data.union_entity)
    _optional(
        registration,
        "dtTransfFinsLucr",
        data.profit_transformation_date,
        lambda value: value.isoformat(),
    )
    _optional(registration, "dtObito", data.death_date, lambda value: value.isoformat())
    _optional(registration, "indPertIRRF", data.irrf_belonging)

    contact = child(registration, R1000_NS, "contato")
    child(contact, R1000_NS, "nmCtt", data.contact.name)
    child(contact, R1000_NS, "cpfCtt", data.contact.cpf)
    _optional(contact, "foneFixo", data.contact.landline)
    _optional(contact, "foneCel", data.contact.mobile)
    _optional(contact, "email", data.contact.email)

    for item in data.software_houses:
        software_house = child(registration, R1000_NS, "softHouse")
        child(software_house, R1000_NS, "cnpjSoftHouse", item.cnpj)
        child(software_house, R1000_NS, "nmRazao", item.corporate_name)
        child(software_house, R1000_NS, "nmCont", item.contact_name)
        _optional(software_house, "telefone", item.phone)
        _optional(software_house, "email", item.email)

    if data.efr:
        efr = child(registration, R1000_NS, "infoEFR")
        child(efr, R1000_NS, "ideEFR", data.efr.is_efr)
        _optional(efr, "cnpjEFR", data.efr.efr_cnpj)


def build_r1000(data: R1000Request, event_xml_id: str) -> bytes:
    root = etree.Element(qname(R1000_NS, "Reinf"), nsmap={None: R1000_NS})
    event = child(root, R1000_NS, "evtInfoContri")
    event.set("id", event_xml_id)

    identity = child(event, R1000_NS, "ideEvento")
    child(identity, R1000_NS, "tpAmb", data.identity.environment)
    child(identity, R1000_NS, "procEmi", 1)
    child(identity, R1000_NS, "verProc", data.identity.process_version)

    contributor = child(event, R1000_NS, "ideContri")
    child(contributor, R1000_NS, "tpInsc", data.contributor.registration_type)
    child(contributor, R1000_NS, "nrInsc", data.contributor.registration_number)

    info = child(event, R1000_NS, "infoContri")
    operation_tags = {
        "inclusion": "inclusao",
        "alteration": "alteracao",
        "deletion": "exclusao",
    }
    operation = child(info, R1000_NS, operation_tags[data.operation])
    _period(operation, data.validity)
    if data.registration:
        _registration(operation, data.registration)
    if data.new_validity:
        new_validity = child(operation, R1000_NS, "novaValidade")
        child(new_validity, R1000_NS, "iniValid", data.new_validity.start)
        _optional(new_validity, "fimValid", data.new_validity.end)
    return serialize_xml(root)
