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
from anthropic import Anthropic
from medico import chamar_medico_claude

# --- BANCO E CONFIGURAÇÕES ---
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
ML_ACCESS_TOKEN = os.environ.get("ML_ACCESS_TOKEN", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

client = AsyncIOMotorClient(MONGO_URI)
db = client["robo_dropshipping"]
cliente_ia = Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None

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

# --- FUNÇÃO 1: EXTRAIR PREÇO DO FORNECEDOR ---
def extrair_preco_atual_fornecedor(url: str) -> float:
    # Tenta primeiro pela API oficial se for link MLB (muito mais rápido e sem bloqueio)
    padrao_mlb = re.search(r"MLB-?(\d+)", url, re.IGNORECASE)
    if padrao_mlb:
        id_mlb = f"MLB{padrao_mlb.group(1)}"
        try:
            r = requests.get(f"https://mercadolibre.com{id_mlb}", timeout=8)
            if r.status_code == 200:
                dados_api = r.json()
                if dados_api.get("status") != "active":
                    raise ValueError("Anúncio pausado no fornecedor (API).")
                return float(dados_api.get("price", 0))
        except ValueError:
            raise
        except Exception:
            pass

    # Fallback: Scraping HTML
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
        if "anuncio pausado" in texto_pagina or "anúncio pausado" in texto_pagina or ("ultimo disponivel" not in texto_pagina and not botao_comprar):
            raise ValueError("Estoque zerado ou anúncio pausado no fornecedor.")

        meta_price = soup.find('meta', {'property': 'item-price'}) or soup.find('meta', {'itemprop': 'price'})
        if meta_price and meta_price.get('content'):
            return float(meta_price['content'])

        script_json = soup.find('script', {'type': 'application/ld+json'})
        if script_json and script_json.string:
            dados = json.loads(script_json.string)
            if isinstance(dados, list):
                for item in dados:
                    if item.get('@type') == 'Product' or 'offers' in item:
                        return float(item['offers']['price'])
            elif dados.get('offers', {}).get('price'):
                return float(dados['offers']['price'])

        raise ValueError("Preço não localizado na página do fornecedor.")
    except Exception as e:
        raise RuntimeError(str(e))

# --- ATUALIZAÇÃO REAL NA API DO MERCADO LIVRE ---
def atualizar_anuncio_na_plataforma(id_anuncio: str, novo_preco: float, pausar: bool = False) -> bool:
    if not ML_ACCESS_TOKEN or ML_ACCESS_TOKEN == "SEU_ACCESS_TOKEN_REAL_AQUI":
        add_log(f"⚠️ [SIMULAÇÃO] Token ML não configurado no Render. Ação em {id_anuncio}: {'PAUSAR' if pausar else f'R$ {novo_preco}'}", "warning")
        return False
def atualizar_anuncio_na_plataforma(id_anuncio: str, novo_preco: float, pausar: bool = False, saldo_fornecedor: int = 5) -> bool:
    if not ML_ACCESS_TOKEN or ML_ACCESS_TOKEN == "SEU_ACCESS_TOKEN_REAL_AQUI":
        add_log(f"⚠️ [SIMULAÇÃO ML] Token não configurado. {id_anuncio}: {'PAUSAR' if pausar else f'R$ {novo_preco} | Estoque: {saldo_fornecedor}'}", "warning")
        return False

    # Deixa sempre uma margem de segurança de 2 unidades a menos que o fornecedor (máx 5)
    estoque_seguro_meu = max(0, min(5, saldo_fornecedor - 2))
    if estoque_seguro_meu <= 0:
        pausar = True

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

    url_api = f"https://mercadolibre.com{id_anuncio}"
    headers = {"Authorization": f"Bearer {ML_ACCESS_TOKEN}", "Content-Type": "application/json"}
    payload = {"status": "paused"} if pausar else {"price": novo_preco, "status": "active"}

    try:
        res = requests.put(url_api, json=payload, headers=headers, timeout=10)
        if res.status_code == 200:
            acao = "PAUSADO por segurança" if pausar else f"atualizado para R$ {novo_preco}"
            add_log(f"✅ [ML API] Anúncio {id_anuncio} {acao}.")
            return True
        else:
            add_log(f"❌ [ML API] Falha ao atualizar {id_anuncio}: {res.text}", "error")
            return False
    except Exception as e:
        add_log(f"❌ [ML API] Erro de conexão em {id_anuncio}: {e}", "error")
        return False

# --- FUNÇÃO 2: VERIFICAR CENÁRIO INDIVIDUAL ---
@api_router.post("/vendas/verificar-cenario")
async def verificar_e_vender(produto: ProdutoMonitorado):
    add_log(f"🔍 Varrendo fornecedor do anúncio {produto.id_anuncio_meu}...")
    try:
        preco_real_fornecedor = extrair_preco_atual_fornecedor(str(produto.link_fornecedor))
    except Exception as erro_cenario:
        add_log(f"🚨 Mudança crítica em {produto.id_anuncio_meu}: {erro_cenario}", "error")
        diagnostico = chamar_medico_claude(
            tipo_erro="Falha cenario fornecedor",
            detalhe_erro=str(erro_cenario),
            onde_aconteceu="vendas.py - verificar_e_vender"
        )
        await db.status_checks.insert_one({
            "client_name": "Medico Claude",
            "timestamp": datetime.now(timezone.utc),
            "detail": f"DIAGNOSTICO CENARIO: {diagnostico}"
        })
        atualizar_anuncio_na_plataforma(produto.id_anuncio_meu, 0, pausar=True)
        await db.products.update_one(
            {"remote_id": produto.id_anuncio_meu},
            {"$set": {"status": "paused", "ultima_verificacao": datetime.now(timezone.utc)}}
        )
        return {"status": "analisado_e_pausado", "motivo": f"Inconsistência no fornecedor: {erro_cenario}. Anúncio pausado."}

    if preco_real_fornecedor > produto.preco_custo_atual:
        novo_preco_venda = round(preco_real_fornecedor * produto.markup, 2)
        if preco_real_fornecedor > (produto.preco_custo_atual * 1.30):
            atualizar_anuncio_na_plataforma(produto.id_anuncio_meu, novo_preco_venda, pausar=True)
            await db.products.update_one({"remote_id": produto.id_anuncio_meu}, {"$set": {"status": "paused"}})
            return {"status": "analisado_e_pausado", "motivo": "Aumento >30%. Pausado para revisão.", "preco_fornecedor_detectado": preco_real_fornecedor}

        atualizar_anuncio_na_plataforma(produto.id_anuncio_meu, novo_preco_venda, pausar=False)
        await db.products.update_one(
            {"remote_id": produto.id_anuncio_meu},
            {"$set": {"preco_custo": preco_real_fornecedor, "preco_venda": novo_preco_venda, "status": "active"}}
        )
        return {"status": "cenario_atualizado", "acao": "Preço reajustado.", "novo_preco_venda": novo_preco_venda}
    else:
        preco_venda_normal = round(produto.preco_custo_atual * produto.markup, 2)
        atualizar_anuncio_na_plataforma(produto.id_anuncio_meu, preco_venda_normal, pausar=False)
        await db.products.update_one(
            {"remote_id": produto.id_anuncio_meu},
            {"$set": {"preco_venda": preco_venda_normal, "status": "active", "ultima_verificacao": datetime.now(timezone.utc)}},
            upsert=True
        )
        return {"status": "autorizado_para_venda", "preco_venda_ativo": preco_venda_normal, "preco_fornecedor_atual": preco_real_fornecedor}

# --- PILOTO AUTOMÁTICO: VARRE TODOS OS PRODUTOS DO BANCO SOZINHO ---
async def sincronizar_tudo():
    global BOT_RODANDO
    if BOT_RODANDO:
        return
    BOT_RODANDO = True
    add_log("🤖 [PILOTO AUTOMÁTICO] Iniciando varredura geral de estoque e preços...")
    try:
        produtos = await db.products.find({"link_fornecedor": {"$exists": True}}).to_list(200)
        if not produtos:
            add_log("ℹ️ Nenhum produto vinculado no banco para varredura automática.")
            return

        for prod in produtos:
            try:
                item = ProdutoMonitorado(
                    id_anuncio_meu=prod.get("remote_id") or prod.get("id_interno"),
                    link_fornecedor=prod["link_fornecedor"],
                    preco_custo_atual=float(prod.get("preco_custo", 0)),
                    markup=float(prod.get("markup", 1.6))
                )
                await verificar_e_vender(item)
            except Exception as e:
                add_log(f"⚠️ Erro ao auditar produto {prod.get('remote_id')}: {e}", "error")
        add_log(f"✅ [PILOTO AUTOMÁTICO] Varredura concluída ({len(produtos)} itens verificados).")
    finally:
        BOT_RODANDO = False

# --- PROCESSADOR DE EVENTOS EXTERNOS (ML, SHOPEE, WHATSAPP/OLX/MARKETPLACE) ---
async def processar_evento_externo(plataforma: str, dados: dict):
    plat = plataforma.lower()
    add_log(f"⚡ Processando evento autônomo de: {plat.upper()}")

    # 1. MERCADO LIVRE (Perguntas de clientes ou notificações de venda)
    if plat in ["mercadolivre", "ml"]:
        topico = dados.get("topic", "")
        resource = dados.get("resource", "")
        if topico == "questions" and ML_ACCESS_TOKEN and cliente_ia:
            id_pergunta = resource.split("/")[-1]
            headers = {"Authorization": f"Bearer {ML_ACCESS_TOKEN}"}
# --- ADICIONE NO TOPO DO VENDAS.PY (JUNTO COM AS OUTRAS VARIÁVEIS) ---
WHATSAPP_API_URL = os.environ.get("WHATSAPP_API_URL", "") # Ex: https://sua-api.com
WHATSAPP_API_KEY = os.environ.get("WHATSAPP_API_KEY", "") # Token da Evolution API, Z-API ou Meta
ML_AFILIADO_TAG = os.environ.get("ML_AFILIADO_TAG", "")

def enviar_mensagem_whatsapp(telefone: str, texto: str) -> bool:
    """Envia a resposta gerada pela IA de volta para o WhatsApp do cliente."""
    if not WHATSAPP_API_URL or not WHATSAPP_API_KEY:
        add_log(f"⚠️ [WHATSAPP SIMULAÇÃO] Para {telefone}: {texto[:80]}...", "warning")
        return False

    headers = {
        "Content-Type": "application/json",
        "apikey": WHATSAPP_API_KEY,             # Padrão Evolution API
        "Client-Token": WHATSAPP_API_KEY,       # Padrão Z-API
        "Authorization": f"Bearer {WHATSAPP_API_KEY}" # Padrão Meta Cloud API
    }
    # Payload compatível com Evolution API e Z-API
    payload = {
        "number": telefone,
        "phone": telefone,
        "text": texto,
        "message": texto
    }
    try:
        r = requests.post(WHATSAPP_API_URL, json=payload, headers=headers, timeout=12)
        if r.status_code in:
            add_log(f"✅ [WHATSAPP ENVIADO] Resposta entregue para {telefone}")
            return True
        add_log(f"❌ [WHATSAPP ERRO] Status {r.status_code}: {r.text[:100]}", "error")
    except Exception as e:
        add_log(f"❌ [WHATSAPP FALHA] {e}", "error")
    return False

def buscar_oferta_afiliado_para_chat(consulta: str) -> str:
    """Busca o melhor produto no ML para a dúvida do cliente e monta o link de afiliado."""
    try:
        url = f"https://mercadolibre.com{consulta}&sort=sold_quantity_desc&limit=2"
        r = requests.get(url, timeout=8)
        if r.status_code == 200:
            resultados = r.json().get("results", [])
            if resultados:
                sugestoes = []
                for item in resultados:
                    link_limpo = item["permalink"].split("?").split("#")
                    link_afiliado = f"{link_limpo}?{ML_AFILIADO_TAG}" if ML_AFILIADO_TAG else link_limpo
                    sugestoes.append(f"- {item['title']} | R$ {item['price']:.2f} | Link: {link_afiliado}")
                return "\n".join(sugestoes)
    except Exception:
        pass
    return ""
    # 3. WHATSAPP / OLX / FACEBOOK MARKETPLACE (Atendimento, busca de oferta e fechamento autônomo)
    elif plat in ["whatsapp", "olx", "marketplace"]:
        # Extrai número e texto de diferentes formatos (Evolution API, Z-API ou JSON simples)
        data_ev = dados.get("data", dados)
        key_ev = data_ev.get("key", {})
        if key_ev.get("fromMe"):
            return # Ignora mensagens enviadas pelo próprio robô para não entrar em loop

        telefone_bruto = (
            key_ev.get("remoteJid")
            or dados.get("phone")
            or dados.get("from")
            or ""
        )
        telefone = re.sub(r"\D", "", telefone_bruto)

        msg_obj = data_ev.get("message", {})
        mensagem_cliente = (
            msg_obj.get("conversation")
            or msg_obj.get("extendedTextMessage", {}).get("text")
            or dados.get("text", {}).get("message")
            or dados.get("message")
            or ""
        )

        if not mensagem_cliente or not telefone:
            return

        add_log(f"📱 [WHATSAPP] Cliente {telefone}: {mensagem_cliente[:60]}")

        # Busca ofertas reais no Mercado Livre relacionadas ao que o cliente perguntou
        ofertas_encontradas = buscar_oferta_afiliado_para_chat(mensagem_cliente)

        resposta_vendedor = f"Olá! Vi seu interesse. Encontrei essa oferta incrível com entrega rápida:\n{ofertas_encontradas}"
        if cliente_ia:
            try:
                prompt = f"""Você é um especialista de vendas e atendimento no WhatsApp.
O cliente mandou a seguinte mensagem (pode ter vindo de um anúncio da OLX, Facebook Marketplace, TikTok ou Instagram):
"{mensagem_cliente}"

Produtos reais em oferta no Mercado Livre com nosso link de afiliado:
{ofertas_encontradas if ofertas_encontradas else "Nenhum produto específico pesquisado ainda."}

Regras:
1. Seja simpático, direto e persuasivo (estilo WhatsApp, mensagens curtas e com emojis moderados).
2. Se houver um produto relevante acima, recomende-o destacando preço, segurança da compra pelo Mercado Livre e envio rápido, enviando o Link exato.
3. Se o cliente apenas deu "oi" ou perguntou algo genérico, pergunte o que ele está procurando hoje para enviar as melhores ofertas."""

                resp_ia = cliente_ia.messages.create(
                    model="claude-3-5-haiku-latest",
                    max_tokens=350,
                    messages=[{"role": "user", "content": prompt}]
                )
                resposta_vendedor = resp_ia.content.text.strip()
            except Exception as e:
                add_log(f"⚠️ Erro na IA do WhatsApp: {e}", "warning")

        await db.leads_chat.insert_one({
            "origem": plat,
            "contato": telefone,
            "mensagem_cliente": mensagem_cliente,
            "resposta_ia": resposta_vendedor,
            "timestamp": datetime.now(timezone.utc)
        })

        # Dispara a resposta automaticamente no WhatsApp do cliente!
        enviar_mensagem_whatsapp(telefone, resposta_vendedor)
from fastapi import FastAPI, Request, BackgroundTasks, Query, Response

# --- VERIFICAÇÃO OBRIGATÓRIA DA API OFICIAL DO WHATSAPP (META) ---
@app.get("/webhook/{plataforma}")
async def verificar_webhook_meta(
    plataforma: str,
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge: str = Query(None, alias="hub.challenge")
):
    token_esperado = os.environ.get("WHATSAPP_VERIFY_TOKEN", "meu_token_secreto_123")
    if hub_mode == "subscribe" and hub_verify_token == token_esperado:
        vendas.add_log(f"✅ Webhook oficial da Meta ({plataforma}) verificado com sucesso!")
        return Response(content=hub_challenge, media_type="text/plain")
    return Response(content="Token de verificação inválido", status_code=403)
ESTOQUE_MINIMO_SEGURO = int(os.environ.get("ESTOQUE_MINIMO_SEGURO", 3))

def consultar_fornecedor_completo(url: str) -> dict:
    """
    Consulta preço E saldo disponível real (`available_quantity`) do fornecedor.
    Bloqueia automaticamente se o saldo for menor que ESTOQUE_MINIMO_SEGURO.
    """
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
                    raise ValueError(f"Saldo insuficiente no fornecedor ({saldo} un. disponíveis; mínimo exigido: {ESTOQUE_MINIMO_SEGURO}).")

                return {"preco": preco, "saldo": saldo, "status": status}
        except ValueError:
            raise
        except Exception:
            pass

    # Fallback via HTML caso não seja link padrão MLB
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
            raise ValueError("Apenas 1 unidade no fornecedor (risco de ruptura). Bloqueado por segurança.")

        # Tenta capturar quantidade disponível no texto (ex: "(15 disponíveis)")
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
# Dentro do loop de resultados da busca:
saldo_item = int(item.get("available_quantity", 0))
if saldo_item < 3:
    continue  # Pula produtos com menos de 3 unidades em estoque!

