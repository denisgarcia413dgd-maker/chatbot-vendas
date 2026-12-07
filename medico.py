import os
from datetime import datetime, timezone
from pathlib import Path
import requests

# Pasta relativa: funciona no PC (VS Code) e no celular (Termux)
PASTA_LOGS = Path(__file__).resolve().parent / "logs"
ARQUIVO_ERROS = PASTA_LOGS / "erros_bot.txt"


def salvar_erro_local(tipo_erro: str, detalhe_erro: str, onde_aconteceu: str):
    PASTA_LOGS.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    bloco = (
        f"[{agora}]\n"
        f"Local: {onde_aconteceu}\n"
        f"Tipo: {tipo_erro}\n"
        f"Detalhe: {detalhe_erro}\n"
        f"{'-' * 40}\n"
    )
    with ARQUIVO_ERROS.open("a", encoding="utf-8") as f:
        f.write(bloco)
    return bloco


def chamar_medico_claude(tipo_erro: str, detalhe_erro: str, onde_aconteceu: str):
    # 1) Sempre registra localmente primeiro (gratis e offline)
    registro = salvar_erro_local(tipo_erro, detalhe_erro, onde_aconteceu)

    # 2) So chama a IA se houver chave configurada
    chave = os.environ.get("ANTHROPIC_API_KEY")
    if not chave:
        print("Medico offline: erro salvo em logs/erros_bot.txt")
        return registro

    prompt = f"""
    Voce e o medico de um robo de dropshipping em Python / FastAPI / MongoDB.
    Analise este erro e devolva em 3 linhas: 1) Causa provavel, 2) Arquivo e linha para corrigir, 3) Codigo corrigido.
    Erro em: {onde_aconteceu}
    Tipo: {tipo_erro}
    Detalhe: {detalhe_erro}
    NAO invente dados de cliente. NAO peca CPF.
    """

    try:
        resposta = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": chave,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": "claude-3-5-sonnet-20241022",
                "max_tokens": 800,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=20,
        )
        resposta.raise_for_status()
        dados = resposta.json()
        return dados["content"][0]["text"]
    except Exception as e:
        print(f"Medico falhou na API (mas salvou local): {e}")
        return registro

