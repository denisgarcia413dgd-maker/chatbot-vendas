import re
import json
import os
import collections
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, HttpUrl
from motor.motor_asyncio import AsyncIOMotorClient
import requests
from bs4 import BeautifulSoup
from google import genai
from anthropic import Anthropic
from medico import chamar_medico_claude

# --- CONFIGURAÇÕES E CHAVES DE AMBIENTE ---
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
ML_ACCESS_TOKEN = os.environ.get("ML_ACCESS_TOKEN", "")
ML_AFILIADO_TAG = os.environ.get("ML_AFILIADO_TAG", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ESTOQUE_MINIMO_SEGURO = int(os.environ.get("ESTOQUE_MINIMO_SEGURO", 3))

# --- WHATSAPP CLOUD API OFICIAL (META) ---
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_ID = os.environ.get("WHATSAPP_PHONE_ID", "")

client = AsyncIOMotorClient(MONGO_URI)
db = client["robo_dropshipping"]

cliente_gemini = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
cliente_claude = Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None

api_router = APIRouter()
router = api_router

LOGS_MEMORIA = collections.deque(maxlen=100)
BOT_RODANDO = False

def add_log(msg: str, level: str = "info"):
    LOGS_MEMORIA.appendleft({
        "message": msg,
        "level": level,
        "created_at": datetime.now(timezone.utc).isoformat()
    })
    print(msg)

# --- CÉREBRO IA HÍBRIDO (GEMINI PRIMEIRO, CLAUDE COMO BACKUP) ---
def pensar_com_ia(prompt: str, max_tokens: int = 400) -> str:
    if cliente_gemini:
        try:
            resp = cliente_gemini.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )
            if resp and resp.text:
                return resp.text.strip()
        except Exception as e:
            add_log(f"⚠️ Gemini oscilou, acionando backup Claude: {e}", "warning")

    if cliente_claude:
        try:
            resp = cliente_claude.messages.create(
                model="claude-3-5-haiku-latest",
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}]
            )
            return resp.content.text.strip()
        except Exception as e:
            add_log(f"⚠️ Erro no backup Claude: {e}", "warning")

    return ""

# --- MODELOS ---
class DeliveryAddress(BaseModel):
    street: str
    number: str
    city: str
    state: str
    zip_code: str
    recipient_name: str
    cpf: str

class OrderWebhookInput(BaseModel):
    resource_id: str
    topic: str
    status: str
    item_id: str
    quantity: int
    shipping_address: DeliveryAddress

class ProdutoMonitorado(BaseModel):
    id_anuncio_meu: str
    link_fornecedor: HttpUrl
    preco_custo_atual: float
    markup: float = 1.6

# --- ENVIO OFICIAL VIA WHATSAPP CLOUD API (META) ---
def enviar_mensagem_whatsapp_meta(telefone_destino: str, texto: str) -> bool:
    if not WHATSAPP_TOKEN or not WHATSAPP_PHONE_ID:
        add_log(f"⚠️ [WHATSAPP SIMULAÇÃO] Para {telefone_destino}: {texto[:80]}...", "warning")
        return False

    url = f"https://facebook.com{WHATSAPP_PHONE_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json"
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": telefone_destino,
        "type": "text",
        "text": {"preview_url": True, "body": texto}
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=12)
        if r.status_code in (200, 201, 204):
    ...
# ou:
if r.status_code == 200:
    ...
add_log(f"✅ [WHATSAPP META] Mensagem enviada para {telefone_destino}!")
            return True
        add_log(f"❌ [WHATSAPP META ERRO] {r.status_code}: {r.text[:150]}", "error")
    except Exception as e:
        add_log(f"❌ [WHATSAPP META FALHA] {e}", "error")
    return False

# --- BUSCA DE OFERTAS COM TRAVA DE SALDO SEGURO ---
def buscar_oferta_afiliado_para_chat(consulta: str) -> str:
    try:
        url = f"https://mercadolibre.com{consulta}&sort=sold_quantity_desc&limit=8"
        r = requests.get(url, timeout=8)
        if r.status_code == 200:
            resultados = r.json().get("results", [])
            sugestoes = []
            for item in resultados:
                saldo = int(item.get("available_quantity", 0))
                if saldo < ESTOQUE_MINIMO_SEGURO:
                    continue  # Bloqueia produtos com menos de 3 unidades em estoque!
                link_limpo = item["permalink"].split("?").split("#")
                link_afiliado = f"{link_limpo}?{ML_AFILIADO_TAG}" if ML_AFILIADO_TAG else link_limpo
                sugestoes.append(f"- {item['title']} | R$ {item['price']:.2f} ({saldo} em estoque) | Link: {link_afiliado}")
                if len(sugestoes) >= 2:
                    break
            return "\n".join(sugestoes)
    except Exception:
        pass
    return ""

# --- AUDITORIA DE FORNECEDOR (PREÇO + SALDO REAL) ---
def consultar_fornecedor_completo(url: str) -> dict:
    padrao_mlb = re.search(r"MLB-?(\d+)", url, re.IGNORECASE)
    if padrao_mlb:
        id_mlb = f"MLB{padrao_mlb.group(1)}"
        try:
            r = requests.get(f"https://mercadolibre.com{id_mlb}", timeout=8)
            if r.status_code == 200:
                dados_api = r.json()
                status = dados_api.get("status", "")
                saldo = int(dados_api.get("available_quantity", 0))
                preco = float(dados_api.get("price", 0))

                if status != "active":
                    raise ValueError("Anúncio pausado no fornecedor.")
                if saldo < ESTOQUE_MINIMO_SEGURO:
                    raise ValueError(f"Saldo insuficiente ({saldo} un. disponíveis; mínimo: {ESTOQUE_MINIMO_SEGURO}).")

                return {"preco": preco, "saldo": saldo, "status": status}
        except ValueError:
            raise
        except Exception:
            pass

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "pt-BR,pt;q=0.9"
    }
    try:
        resposta = requests.get(url, headers=headers, timeout=10)
        if resposta.status_code == 404:
            raise ValueError("Link do fornecedor não existe mais - 404")

        soup = BeautifulSoup(resposta.text, 'html.parser')
        texto_pagina = soup.get_text().lower()

        botao_comprar = soup.find('button', class_=re.compile(r'.*ui-pdp-actions__button.*'))
        if "anuncio pausado" in texto_pagina or "anúncio pausado" in texto_pagina or not botao_comprar:
            raise ValueError("Estoque zerado ou anúncio pausado no fornecedor.")

        if "último disponível" in texto_pagina or "ultimo disponivel" in texto_pagina:
            raise ValueError("Apenas 1 unidade no fornecedor. Bloqueado por segurança.")

        match_qtd = re.search(r"\((\d+)\s+dispon[ií]ve", texto_pagina)
        saldo_html = int(match_qtd.group(1)) if match_qtd else ESTOQUE_MINIMO_SEGURO
        if saldo_html < ESTOQUE_MINIMO_SEGURO:
            raise ValueError(f"Saldo baixo detectado ({saldo_html} un.). Bloqueado por segurança.")

        meta_price = soup.find('meta', {'property': 'item-price'}) or soup.find('meta', {'itemprop': 'price'})
        if meta_price and meta_price.get('content'):
            return {"preco": float(meta_price['content']), "saldo": saldo_html, "status": "active"}

        script_json = soup.find('script', {'type': 'application/ld+json'})
        if script_json and script_json.string:
            dados = json.loads(script_json.string)
            if isinstance(dados, list):
                for item in dados:
                    if item.get('@type') == 'Product' or 'offers' in item:
                        return {"preco": float(item['offers']['price']), "saldo": saldo_html, "status": "active"}
            elif dados.get('offers', {}).get('price'):
                return {"preco": float(dados['offers']['price']), "saldo": saldo_html, "status": "active"}

        raise ValueError("Preço não localizado na página do fornecedor.")
    except Exception as e:
        raise RuntimeError(str(e))

# --- ATUALIZAÇÃO REAL NA API DO MERCADO LIVRE COM MARGEM DE ESTOQUE ---
def atualizar_anuncio_na_plataforma(id_anuncio: str, novo_preco: float, pausar: bool = False, saldo_fornecedor: int = 5) -> bool:
    estoque_seguro_meu = max(0, min(5, saldo_fornecedor - 2))
    if estoque_seguro_meu <= 0:
        pausar = True

    if not ML_ACCESS_TOKEN or ML_ACCESS_TOKEN == "SEU_ACCESS_TOKEN_REAL_AQUI":
        add_log(f"⚠️ [SIMULAÇÃO ML] {id_anuncio}: {'PAUSAR' if pausar else f'R$ {novo_preco} ({estoque_seguro_meu} un.)'}", "warning")
        return False

    url_api = f"https://mercadolibre.com{id_anuncio}"
    headers = {"Authorization": f"Bearer {ML_ACCESS_TOKEN}", "Content-Type": "application/json"}
    payload = {"status": "paused", "available_quantity": 0} if pausar else {
        "price": novo_preco,
        "available_quantity": estoque_seguro_meu,
        "status": "active"
    }

    try:
        res = requests.put(url_api, json=payload, headers=headers, timeout=10)
        if res.status_code == 200:
            acao = "PAUSADO (sem saldo seguro)" if pausar else f"atualizado: R$ {novo_preco} ({estoque_seguro_meu} un. seguras)"
            add_log(f"✅ [ML API] Anúncio {id_anuncio} {acao}.")
            return True
        add_log(f"❌ [ML API] Falha ao atualizar {id_anuncio}: {res.text}", "error")
    except Exception as e:
        add_log(f"❌ [ML API] Erro de conexão em {id_anuncio}: {e}", "error")
    return False

# --- ROTA: VERIFICAR CENÁRIO INDIVIDUAL ---
@api_router.post("/vendas/verificar-cenario")
async def verificar_e_vender(produto: ProdutoMonitorado):


