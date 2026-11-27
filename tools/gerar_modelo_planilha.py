"""Gera a planilha-modelo de importação do R-4010 (versão simples).

Uso (na raiz do projeto):
    .venv\\Scripts\\python.exe tools\\gerar_modelo_planilha.py

Aba "R-4010": só o cabeçalho, uma linha por pagamento.
Aba "Instruções": o que vai em cada coluna.
"""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

DESTINO = Path(__file__).resolve().parents[1] / "src" / "reinf_service" / "static"
ARQUIVO = DESTINO / "modelo-importacao-efd-reinf.xlsx"

# (cabeçalho, obrigatório, o que informar, exemplo, largura, formato da coluna)
COLUNAS = [
    ("Competência", "Sim", "Mês do pagamento, no formato MM/AAAA.", "10/2026", 14, "@"),
    ("CPF do beneficiário", "Sim", "Só os 11 números, sem ponto ou traço.", "12345678909", 20, "@"),
    ("CNPJ do estabelecimento", "Sim", "Os 14 números do CNPJ da unidade pagadora.", "12345678000199", 24, "@"),
    ("Natureza do rendimento", "Sim", "Código de 5 dígitos da Tabela 01 da EFD-Reinf.", "11009", 22, "@"),
    ("Data do pagamento", "Sim", "Data em que o valor foi pago (DD/MM/AAAA), dentro da competência.", "05/10/2026", 18, "DD/MM/YYYY"),
    ("Rendimento bruto", "Sim", "Valor bruto pago, em reais.", "1500,00", 18, "#,##0.00"),
    ("Rendimento tributável", "Quando houver IR", "Parte do valor sujeita ao imposto de renda.", "1500,00", 20, "#,##0.00"),
    ("IR retido", "Não", "Imposto de renda retido na fonte, em reais.", "120,50", 14, "#,##0.00"),
]

LETRAS = "ABCDEFGH"


def gerar() -> Path:
    workbook = Workbook()
    dados = workbook.active
    dados.title = "R-4010"
    negrito = Font(bold=True)
    fundo = PatternFill("solid", fgColor="E6EFF5")
    for indice, (titulo, _obrig, _desc, _ex, largura, formato) in enumerate(COLUNAS):
        letra = LETRAS[indice]
        celula = dados.cell(row=1, column=indice + 1, value=titulo)
        celula.font = negrito
        celula.fill = fundo
        dados.column_dimensions[letra].width = largura
        dados.column_dimensions[letra].number_format = formato
    dados.freeze_panes = "A2"
    numeros = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True)
    numeros.error = "Informe um valor em reais (número maior ou igual a zero)."
    dados.add_data_validation(numeros)
    numeros.add("F2:H5000")

    ajuda = workbook.create_sheet("Instruções")
    ajuda.append(["Como preencher a aba R-4010"])
    ajuda["A1"].font = Font(bold=True, size=13)
    ajuda.append(["Uma linha para cada pagamento. Pagamentos do mesmo CPF, estabelecimento e competência viram um único evento."])
    ajuda.append(["Não altere os nomes das colunas. Linhas em branco são ignoradas."])
    ajuda.append([])
    ajuda.append(["Coluna", "Obrigatório", "O que informar", "Exemplo"])
    for celula in ajuda[5]:
        celula.font = negrito
        celula.fill = fundo
    for titulo, obrigatorio, descricao, exemplo, _largura, _formato in COLUNAS:
        ajuda.append([titulo, obrigatorio, descricao, exemplo])
    for linha in ajuda.iter_rows(min_row=6):
        for celula in linha:
            celula.alignment = Alignment(vertical="top", wrap_text=True)
    for letra, largura in zip("ABCD", (26, 18, 60, 16)):
        ajuda.column_dimensions[letra].width = largura

    workbook.save(ARQUIVO)
    return ARQUIVO


if __name__ == "__main__":
    caminho = gerar()
    print(f"Modelo gerado: {caminho} ({caminho.stat().st_size} bytes)")
