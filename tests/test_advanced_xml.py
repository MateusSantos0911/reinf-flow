from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from lxml import etree

from reinf_service.event_schemas import R4010Request, R4020Request, R4099Request
from reinf_service.schema_catalog import get_schema_catalog
from reinf_service.signing import A1Certificate, sign_event_xml
from reinf_service.xml_builders import build_r4010, build_r4020, build_r4099
from reinf_service.xsd_validation import validate_xml

EVENT_ID = "ID1123456780001992026080712304500001"


def certificate() -> A1Certificate:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test A1")]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test A1")]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    return A1Certificate(key, cert)


def test_complete_r4010_is_valid_against_official_xsd():
    request = R4010Request.model_validate(
        {
            "identity": {"environment": 2, "period": "2026-08"},
            "contributor": {"registration_type": 1, "registration_number": "12345678"},
            "establishment": {
                "registration_type": 1,
                "registration_number": "12345678000199",
            },
            "beneficiary_cpf": "12345678901",
            "dependents": [{"cpf": "10987654321", "relationship": 1}],
            "payments": [
                {
                    "nature_code": "12001",
                    "payment_date": "2026-08-05",
                    "gross_amount": "10000.00",
                    "taxable_amount": "8000.00",
                    "income_tax_amount": "1200.00",
                    "judicial_origin": True,
                    "foreign_residence_country": "105",
                    "deductions": [
                        {
                            "deduction_type": 1,
                            "amount": "100.00",
                            "pension_beneficiaries": [
                                {"cpf": "10987654321", "amount": "100.00"}
                            ],
                        }
                    ],
                    "exempt_income": [{"exemption_type": 1, "amount": "200.00"}],
                    "retention_processes": [
                        {
                            "process_type": 1,
                            "process_number": "123456",
                            "not_withheld_amount": "10.00",
                            "suspended_deductions": [
                                {"deduction_type": 1, "amount": "5.00"}
                            ],
                        }
                    ],
                    "rra": {
                        "process_type": 1,
                        "process_number": "123",
                        "resource_origin": 1,
                        "months": "12.0",
                        "resource_origin_cpf": "12345678901",
                        "court_expenses": {
                            "court_costs_amount": "10.00",
                            "lawyer_expenses_amount": "20.00",
                            "lawyers": [
                                {
                                    "registration_type": 2,
                                    "registration_number": "12345678901",
                                    "amount": "20.00",
                                }
                            ],
                        },
                    },
                    "judicial_process": {
                        "process_number": "999",
                        "resource_origin": 1,
                        "resource_origin_cpf": "12345678901",
                    },
                    "foreign_payment": {
                        "nif_indicator": 1,
                        "beneficiary_nif": "ABC123",
                        "taxation_form": "10",
                        "address": {"city": "Lisboa", "phone": "351210000000"},
                    },
                }
            ],
            "health_plans": [
                {
                    "operator_cnpj": "12345678000199",
                    "ans_registration": "123456",
                    "holder_amount": "300.00",
                    "reimbursements": [
                        {
                            "provider_registration_type": 1,
                            "provider_registration_number": "98765432000100",
                            "current_year_amount": "25.00",
                        }
                    ],
                    "dependents": [{"cpf": "10987654321", "amount": "150.00"}],
                }
            ],
        }
    )
    signed = sign_event_xml(build_r4010(request, EVENT_ID), certificate())
    validate_xml(signed, get_schema_catalog().select("R-4010", 2).path)
    root = etree.fromstring(signed)
    assert root.xpath("string(.//*[local-name()='cpfOrigRecurso'])") == "12345678901"
    assert root.xpath("string(.//*[local-name()='qtdMesesRRA'])") == "12,0"


def test_complete_r4020_is_valid_against_official_xsd():
    request = R4020Request.model_validate(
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
                    "aggregated_tax_base": "2500.00",
                    "aggregated_tax_amount": "100.00",
                    "retention_processes": [
                        {
                            "process_type": 2,
                            "process_number": "123456",
                            "suspended_ir_base": "100.00",
                            "ir_not_withheld": "10.00",
                        }
                    ],
                    "judicial_process": {
                        "process_number": "999",
                        "resource_origin": 1,
                        "resource_origin_cnpj": "12345678000199",
                    },
                    "foreign_payment": {
                        "nif_indicator": 1,
                        "beneficiary_nif": "NIF123",
                        "payer_relationship": "500",
                        "taxation_form": "10",
                    },
                }
            ],
        }
    )
    signed = sign_event_xml(build_r4020(request, EVENT_ID), certificate())
    validate_xml(signed, get_schema_catalog().select("R-4020", 2).path)


def test_r4099_is_valid_against_official_xsd():
    request = R4099Request.model_validate(
        {
            "identity": {"environment": 2, "period": "2026-08"},
            "contributor": {"registration_type": 1, "registration_number": "12345678"},
            "responsible": {
                "name": "Responsavel Teste",
                "cpf": "12345678901",
                "phone": "11999999999",
                "email": "teste@example.com",
            },
            "closing": True,
        }
    )
    signed = sign_event_xml(build_r4099(request, EVENT_ID), certificate())
    validate_xml(signed, get_schema_catalog().select("R-4099", 2).path)


def test_r4099_maps_closing_and_reopening_to_official_fechret_values():
    base_payload = {
        "identity": {"environment": 2, "period": "2026-08"},
        "contributor": {"registration_type": 1, "registration_number": "12345678"},
    }

    closing_xml = etree.fromstring(
        build_r4099(R4099Request.model_validate({**base_payload, "closing": True}), EVENT_ID)
    )
    reopening_xml = etree.fromstring(
        build_r4099(R4099Request.model_validate({**base_payload, "closing": False}), EVENT_ID)
    )

    assert closing_xml.xpath("string(//*[local-name()='fechRet'])") == "0"
    assert reopening_xml.xpath("string(//*[local-name()='fechRet'])") == "1"
