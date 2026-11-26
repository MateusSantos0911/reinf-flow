from __future__ import annotations

from dataclasses import dataclass, field

from lxml import etree

from .xml_utils import parse_xml


@dataclass(frozen=True)
class Occurrence:
    code: str | None
    description: str | None
    location: str | None


@dataclass(frozen=True)
class EventResult:
    event_xml_id: str | None
    receipt_number: str | None
    occurrences: list[Occurrence] = field(default_factory=list)


@dataclass(frozen=True)
class ReinfResult:
    response_code: str | None
    protocol: str | None
    events: list[EventResult]
    raw_xml: str


def _text(node: etree._Element, local_name: str) -> str | None:
    values = node.xpath(f".//*[local-name()='{local_name}']/text()")
    return str(values[0]).strip() if values else None


def parse_reinf_response(xml: str) -> ReinfResult:
    root = parse_xml(xml)
    event_results: list[EventResult] = []
    candidates = root.xpath(
        ".//*[local-name()='retornoEventos']/* | .//*[local-name()='evento'] | .//*[local-name()='retornoEvento']"
    )
    seen: set[tuple[str | None, str | None]] = set()
    for node in candidates:
        event_id = (
            _text(node, "idEvento")
            or _text(node, "idEv")
            or node.get("Id")
            or node.get("id")
        )
        receipt = _text(node, "nrRecArqBase") or _text(node, "nrRecibo")
        key = (event_id, receipt)
        if key in seen or (not event_id and not receipt):
            continue
        seen.add(key)
        occurrences = []
        for occurrence in node.xpath(
            ".//*[local-name()='ocorrencia' or local-name()='regOcorrs']"
        ):
            occurrences.append(
                Occurrence(
                    code=_text(occurrence, "codigo") or _text(occurrence, "codResp"),
                    description=_text(occurrence, "descricao") or _text(occurrence, "dscResp"),
                    location=(
                        _text(occurrence, "localizacaoErroAviso")
                        or _text(occurrence, "localErroAviso")
                    ),
                )
            )
        event_results.append(EventResult(event_id, receipt, occurrences))
    return ReinfResult(
        response_code=_text(root, "cdResposta") or _text(root, "codResp"),
        protocol=_text(root, "protocoloEnvio") or _text(root, "numeroProtocolo"),
        events=event_results,
        raw_xml=xml,
    )
