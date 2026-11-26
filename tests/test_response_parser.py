from reinf_service.response_parser import parse_reinf_response


def test_parse_protocol_response():
    parsed = parse_reinf_response(
        """<Reinf><retornoLoteEventos><status><cdResposta>1</cdResposta></status>
        <dadosRecepcaoLote><protocoloEnvio>ABC123</protocoloEnvio></dadosRecepcaoLote>
        </retornoLoteEventos></Reinf>"""
    )
    assert parsed.response_code == "1"
    assert parsed.protocol == "ABC123"


def test_parse_event_receipt():
    parsed = parse_reinf_response(
        """<Reinf><retornoEventos><evento id="ID1"><idEvento>ID1</idEvento>
        <nrRecibo>1-22-3333-4444-5</nrRecibo></evento></retornoEventos></Reinf>"""
    )
    assert parsed.events[0].event_xml_id == "ID1"
    assert parsed.events[0].receipt_number == "1-22-3333-4444-5"


def test_parse_current_async_event_rejection():
    parsed = parse_reinf_response(
        """<Reinf><retornoLoteEventosAssincrono><status><cdResposta>3</cdResposta></status>
        <retornoEventos><evento Id="ID1"><retornoEvento><Reinf><evtTotal>
        <ideRecRetorno><ideStatus><regOcorrs><localErroAviso>Signature</localErroAviso>
        <codResp>MS0017</codResp><dscResp>Assinatura inválida</dscResp></regOcorrs>
        </ideStatus></ideRecRetorno><infoRecEv><idEv>ID1</idEv></infoRecEv>
        </evtTotal></Reinf></retornoEvento></evento></retornoEventos>
        </retornoLoteEventosAssincrono></Reinf>"""
    )

    assert parsed.response_code == "3"
    assert parsed.events[0].event_xml_id == "ID1"
    assert parsed.events[0].receipt_number is None
    assert parsed.events[0].occurrences[0].code == "MS0017"
    assert parsed.events[0].occurrences[0].description == "Assinatura inválida"
    assert parsed.events[0].occurrences[0].location == "Signature"
