"""Gera a planilha-modelo de importação (R-4010, R-2010 e R-2020).

Uso (na raiz do projeto):
    .venv\\Scripts\\python.exe tools\\gerar_modelo_planilha.py

Uma aba por evento, só com o cabeçalho; preencha apenas as abas que for usar.
A aba "Instruções" explica cada coluna.
"""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

DESTINO = Path(__file__).resolve().parents[1] / "src" / "reinf_service" / "static"
ARQUIVO = DESTINO / "modelo-importacao-efd-reinf.xlsx"
TEXTO, DATA, VALOR = "@", "DD/MM/YYYY", "#,##0.00"

# (cabeçalho, obrigatório, o que informar, exemplo, largura, formato)
ABAS = {
    "R-4010": {
        "resumo": "Pagamentos a pessoa física. Uma linha por pagamento; pagamentos do mesmo CPF, "
                  "estabelecimento e competência viram um único evento.",
        "colunas": [
            ("Competência", "Sim", "Mês do pagamento, no formato MM/AAAA.", "10/2026", 14, TEXTO),
            ("CPF do beneficiário", "Sim", "Só os 11 números, sem ponto ou traço.", "12345678909", 20, TEXTO),
            ("CNPJ do estabelecimento", "Sim", "Os 14 números do CNPJ da unidade pagadora.", "12345678000199", 24, TEXTO),
            ("Natureza do rendimento", "Sim", "Código de 5 dígitos da Tabela 01 da EFD-Reinf.", "11009", 22, TEXTO),
            ("Data do pagamento", "Sim", "Data em que o valor foi pago (DD/MM/AAAA), dentro da competência.", "05/10/2026", 18, DATA),
            ("Rendimento bruto", "Sim", "Valor bruto pago, em reais.", "1500,00", 18, VALOR),
            ("Rendimento tributável", "Quando houver IR", "Parte do valor sujeita ao imposto de renda.", "1500,00", 20, VALOR),
            ("IR retido", "Não", "Imposto de renda retido na fonte, em reais.", "120,50", 14, VALOR),
        ],
    },
    "R-2010": {
        "resumo": "Serviços TOMADOS com cessão de mão de obra ou empreitada (retenção de 11%). "
                  "Uma linha por tipo de serviço de cada nota; linhas com a mesma série e número formam "
                  "uma nota, e notas do mesmo estabelecimento, prestador e competência viram um evento.",
        "colunas": [
            ("Competência", "Sim", "Mês da nota, no formato MM/AAAA.", "10/2026", 14, TEXTO),
            ("CNPJ do contribuinte", "Só com CNO", "CNPJ raiz (8) ou completo de quem declara. Se vazio, usa o raiz do estabelecimento.", "12345678", 20, TEXTO),
            ("Estabelecimento tomador (CNPJ ou CNO)", "Sim", "CNPJ (14) da unidade que contratou ou CNO (12) da obra.", "12345678000199", 28, TEXTO),
            ("CNPJ do prestador", "Sim", "CNPJ (14) de quem prestou o serviço.", "98765432000155", 20, TEXTO),
            ("Obra de construção civil", "Não", "0 = não é obra; 1 = obra de terceiros; 2 = obra própria. Vazio = 0.", "0", 16, TEXTO),
            ("Prestador na CPRB", "Não", "Sim se o prestador contribui sobre a receita bruta (retenção de 3,5%). Vazio = Não.", "Não", 16, TEXTO),
            ("Série da nota", "Sim", "Série da nota fiscal (até 5 caracteres).", "1", 12, TEXTO),
            ("Número da nota", "Sim", "Número da nota fiscal.", "123", 14, TEXTO),
            ("Data de emissão", "Sim", "Data de emissão da nota (DD/MM/AAAA), dentro da competência.", "15/10/2026", 16, DATA),
            ("Valor bruto da nota", "Sim", "Valor bruto total da nota; repita o mesmo valor nas linhas da mesma nota.", "10000,00", 18, VALOR),
            ("Tipo de serviço", "Sim", "Código de 9 dígitos da Tabela 06 (ex.: 100000003 = limpeza, conservação ou zeladoria).", "100000003", 16, TEXTO),
            ("Base da retenção", "Sim", "Base de cálculo da retenção deste tipo de serviço.", "10000,00", 16, VALOR),
            ("Valor retido", "Sim", "Valor da retenção (em regra, 11% da base).", "1100,00", 14, VALOR),
            ("Adicional", "Não", "Adicional para aposentadoria especial, se houver.", "200,00", 12, VALOR),
            ("Observação", "Não", "Observação da nota (até 250 caracteres).", "", 30, TEXTO),
        ],
    },
    "R-2020": {
        "resumo": "Serviços PRESTADOS com cessão de mão de obra ou empreitada (retenção sofrida). "
                  "Uma linha por tipo de serviço de cada nota; notas do mesmo estabelecimento, tomador e "
                  "competência viram um evento.",
        "colunas": [
            ("Competência", "Sim", "Mês da nota, no formato MM/AAAA.", "10/2026", 14, TEXTO),
            ("Estabelecimento prestador (CNPJ)", "Sim", "CNPJ (14) da unidade que prestou o serviço.", "12345678000199", 28, TEXTO),
            ("Tomador (CNPJ ou CNO)", "Sim", "CNPJ (14) de quem contratou ou CNO (12) da obra.", "11222333000181", 22, TEXTO),
            ("Obra de construção civil", "Não", "0 = não é obra; 1 = obra de terceiros; 2 = obra própria. Vazio = 0.", "0", 16, TEXTO),
            ("Série da nota", "Sim", "Série da nota fiscal (até 5 caracteres).", "1", 12, TEXTO),
            ("Número da nota", "Sim", "Número da nota fiscal.", "456", 14, TEXTO),
            ("Data de emissão", "Sim", "Data de emissão da nota (DD/MM/AAAA), dentro da competência.", "20/10/2026", 16, DATA),
            ("Valor bruto da nota", "Sim", "Valor bruto total da nota; repita o mesmo valor nas linhas da mesma nota.", "5000,00", 18, VALOR),
            ("Tipo de serviço", "Sim", "Código de 9 dígitos da Tabela 06.", "100000003", 16, TEXTO),
            ("Base da retenção", "Sim", "Base de cálculo da retenção deste tipo de serviço.", "5000,00", 16, VALOR),
            ("Valor retido", "Sim", "Valor retido pelo tomador.", "550,00", 14, VALOR),
            ("Adicional", "Não", "Adicional para aposentadoria especial, se houver.", "", 12, VALOR),
            ("Observação", "Não", "Observação da nota (até 250 caracteres).", "", 30, TEXTO),
        ],
    },
}


def gerar() -> Path:
    workbook = Workbook()
    workbook.remove(workbook.active)
    negrito = Font(bold=True)
    fundo = PatternFill("solid", fgColor="E6EFF5")
    for nome, aba in ABAS.items():
        dados = workbook.create_sheet(nome)
        for indice, (titulo, *_resto, largura, formato) in enumerate(aba["colunas"], start=1):
            celula = dados.cell(row=1, column=indice, value=titulo)
            celula.font = negrito
            celula.fill = fundo
            letra = get_column_letter(indice)
            dados.column_dimensions[letra].width = largura
            dados.column_dimensions[letra].number_format = formato
        dados.freeze_panes = "A2"

    ajuda = workbook.create_sheet("Instruções")
    ajuda.append(["Como preencher"])
    ajuda["A1"].font = Font(bold=True, size=13)
    ajuda.append([(
        "Preencha só as abas dos eventos que for importar; abas vazias são ignoradas. "
        "Não altere os nomes das colunas nem das abas. Linhas em branco são ignoradas."
    )])
    ajuda.append(["Linhas com erro ficam de fora e aparecem no relatório da importação, com o motivo."])
    for nome, aba in ABAS.items():
        ajuda.append([])
        ajuda.append([f"Aba {nome}"])
        ajuda.cell(ajuda.max_row, 1).font = Font(bold=True, size=12)
        ajuda.append([aba["resumo"]])
        ajuda.append(["Coluna", "Obrigatório", "O que informar", "Exemplo"])
        for celula in ajuda[ajuda.max_row]:
            celula.font = negrito
            celula.fill = fundo
        for titulo, obrigatorio, descricao, exemplo, _largura, _formato in aba["colunas"]:
            ajuda.append([titulo, obrigatorio, descricao, exemplo])
    for linha in ajuda.iter_rows(min_row=2):
        for celula in linha:
            celula.alignment = Alignment(vertical="top", wrap_text=True)
    for letra, largura in zip("ABCD", (34, 16, 70, 18)):
        ajuda.column_dimensions[letra].width = largura

    workbook.save(ARQUIVO)
    return ARQUIVO


if __name__ == "__main__":
    caminho = gerar()
    print(f"Modelo gerado: {caminho} ({caminho.stat().st_size} bytes)")
