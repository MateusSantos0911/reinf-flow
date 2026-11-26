from lxml import etree

from reinf_service.event_schemas import R4010Request, R4020Request
from reinf_service.xml_builders import build_batch, build_r4010, build_r4020

EVENT_ID = "ID1123456780001992026080712304500001"


def r4010_payload() -> R4010Request:
    return R4010Request.model_validate(
        {
            "identity": {"environment": 2, "period": "2026-08"},
            "contributor": {"registration_type": 1, "registration_number": "12345678"},
            "establishment": {
                "registration_type": 1,
                "registration_number": "12345678000199",
            },
            "beneficiary_cpf": "12345678901",
            "payments": [
                {
                    "nature_code": "10002",
                    "payment_date": "2026-08-05",
                    "gross_amount": "1000.00",
                    "taxable_amount": "1000.00",
                    "income_tax_amount": "15.00",
                }
            ],
        }
    )


def r4020_payload() -> R4020Request:
    return R4020Request.model_validate(
        {
            "identity": {"environment": 2, "period": "2026-08"},
            "contributor": {"registration_type": 1, "registration_number": "12345678"},
            "establishment": {
                "registration_type": 1,
                "registration_number": "12345678000199",
            },
            "beneficiary_cnpj": "98765432000100",
            "payments": [
                {
                    "nature_code": "17008",
                    "payment_date": "2026-08-05",
                    "gross_amount": "2500.00",
                    "income_tax_base": "2500.00",
                    "income_tax_amount": "37.50",
                    "csll_base": "2500.00",
                    "csll_amount": "25.00",
                }
            ],
        }
    )


def test_build_r4010_core_structure():
    xml = build_r4010(r4010_payload(), EVENT_ID)
    root = etree.fromstring(xml)
    assert etree.QName(root).localname == "Reinf"
    assert root.xpath("string(.//*[local-name()='evtRetPF']/@id)") == EVENT_ID
    assert root.xpath("string(.//*[local-name()='vlrRendBruto'])") == "1000,00"
    assert root.xpath("string(.//*[local-name()='vlrIR'])") == "15,00"


def test_build_r4020_core_structure():
    xml = build_r4020(r4020_payload(), EVENT_ID)
    root = etree.fromstring(xml)
    assert root.xpath("string(.//*[local-name()='cnpjBenef'])") == "98765432000100"
    assert root.xpath("string(.//*[local-name()='vlrBaseCSLL'])") == "2500,00"
    assert root.xpath("string(.//*[local-name()='vlrCSLL'])") == "25,00"


def test_build_batch_official_envelope():
    event_xml = build_r4010(r4010_payload(), EVENT_ID).decode()
    root = etree.fromstring(build_batch([event_xml]))

    assert root.xpath("local-name(/*/*)") == "envioLoteEventos"
    assert (
        root.xpath("string(.//*[local-name()='ideContribuinte']/*[local-name()='tpInsc'])") == "1"
    )
    assert (
        root.xpath("string(.//*[local-name()='ideContribuinte']/*[local-name()='nrInsc'])")
        == "12345678"
    )
    assert root.xpath("string(.//*[local-name()='evento']/@Id)") == EVENT_ID
