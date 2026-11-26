from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from lxml import etree


class XsdValidationError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


@lru_cache(maxsize=32)
def load_schema(path: str) -> etree.XMLSchema:
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    return etree.XMLSchema(etree.parse(path, parser))


def validate_xml(xml: bytes | str, xsd_path: Path) -> None:
    if not xsd_path.exists():
        raise FileNotFoundError(f"XSD not found: {xsd_path}")
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    data = xml.encode("utf-8") if isinstance(xml, str) else xml
    document = etree.fromstring(data, parser=parser)
    schema = load_schema(str(xsd_path.resolve()))
    if not schema.validate(document):
        raise XsdValidationError([str(error) for error in schema.error_log])
