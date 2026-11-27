from __future__ import annotations

from lxml import etree

from .event_xml_builders import build_r4010, build_r4020, build_r4099, build_r9000
from .xml_utils import LOTE_NS, child, parse_xml, qname, serialize_xml

__all__ = ["build_batch", "build_r4010", "build_r4020", "build_r4099", "build_r9000"]


def build_batch(signed_event_xmls: list[str]) -> bytes:
    if not 1 <= len(signed_event_xmls) <= 50:
        raise ValueError("a batch must contain between 1 and 50 events")

    parsed_events: list[tuple[etree._Element, str]] = []
    contributor: tuple[str, str] | None = None
    for signed_xml in signed_event_xmls:
        signed = parse_xml(signed_xml)
        event_node = next(
            (node for node in signed if etree.QName(node).localname.startswith("evt")), None
        )
        event_id = event_node.get("id") or event_node.get("Id") if event_node is not None else None
        if event_node is None or not event_id:
            raise ValueError("signed event does not contain an event Id")

        registration_type = signed.xpath(
            "string(.//*[local-name()='ideContri']/*[local-name()='tpInsc'])"
        )
        registration_number = signed.xpath(
            "string(.//*[local-name()='ideContri']/*[local-name()='nrInsc'])"
        )
        if not registration_type or not registration_number:
            raise ValueError("signed event does not contain contributor identification")
        event_contributor = (registration_type, registration_number)
        if contributor is None:
            contributor = event_contributor
        elif contributor != event_contributor:
            raise ValueError("all events in a batch must belong to the same contributor")
        parsed_events.append((signed, event_id))

    assert contributor is not None
    root = etree.Element(qname(LOTE_NS, "Reinf"), nsmap={None: LOTE_NS})
    batch = child(root, LOTE_NS, "envioLoteEventos")
    identity = child(batch, LOTE_NS, "ideContribuinte")
    child(identity, LOTE_NS, "tpInsc", contributor[0])
    child(identity, LOTE_NS, "nrInsc", contributor[1])
    events = child(batch, LOTE_NS, "eventos")
    for signed, event_id in parsed_events:
        wrapper = child(events, LOTE_NS, "evento")
        wrapper.set("Id", event_id)
        wrapper.append(signed)
    return serialize_xml(root)
