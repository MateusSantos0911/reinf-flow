from __future__ import annotations

from decimal import ROUND_DOWN, Decimal

from lxml import etree

DS_NS = "http://www.w3.org/2000/09/xmldsig#"
LOTE_NS = "http://www.reinf.esocial.gov.br/schemas/envioLoteEventosAssincrono/v1_00_00"
R4010_NS = "http://www.reinf.esocial.gov.br/schemas/evt4010PagtoBeneficiarioPF/v2_01_02"
R4020_NS = "http://www.reinf.esocial.gov.br/schemas/evt4020PagtoBeneficiarioPJ/v2_01_02"


def qname(namespace: str, local_name: str) -> str:
    return f"{{{namespace}}}{local_name}"


def child(parent: etree._Element, namespace: str, name: str, value=None) -> etree._Element:
    element = etree.SubElement(parent, qname(namespace, name))
    if value is not None:
        element.text = str(value)
    return element


def money(value: Decimal) -> str:
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    return f"{quantized:.2f}".replace(".", ",")


def serialize_xml(root: etree._Element) -> bytes:
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, pretty_print=False)


def parse_xml(xml: bytes | str) -> etree._Element:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=True)
    data = xml.encode("utf-8") if isinstance(xml, str) else xml
    return etree.fromstring(data, parser=parser)
