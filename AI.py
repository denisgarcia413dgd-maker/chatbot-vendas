import re
import json
import random
import os
from fastapi import APIRouter, HTTPException
import requests
from bs4 import BeautifulSoup
from pymongo import MongoClient
from anthropic import Anthropic

router = APIRouter(prefix="/vendas", tags=["Automacao"])

# --- CONFIGURAÇÕES VIA VARIÁVEIS DE AMBIENTE (Configure no painel do Render) ---
ML_ACCESS_TOKEN = os.environ.get("ML_ACCESS_TOKEN", "SEU_ACCESS_TOKEN_REAL_AQUI")
ML_AFILIADO_TAG = os.environ.get("ML_AFILIADO_TAG", "SEU_CODIGO_DE_AFILIADO")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MONGO_URI = os.environ.get("MONGO_URI", "")

GATILHOS_TITULO = ["Envio Rápido", "Original", "Novo Nfe", "Pronta Entrega", "Oferta Do Dia", "Garanta O Seu"]
DB_FILE = "banco_dados.json"

# --- CONEXÃO COM BANCO (MongoDB na Nuvem ou JSON Local de Fallback) ---
colecao_produtos = None
if MONGO_URI:
    try:
        cliente_mongo = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        db_mongo = cliente_mongo["chatbot_vendas"]
        colecao_produtos = db_mongo["produtos_monitorados"]
        print("✅ Conectado ao MongoDB na nuvem!")
    except Exception as e:
        print(f"⚠️ Erro ao conectar MongoDB, usando arquivo local: {e}")

cliente_ia = Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None

def carregar_db():
    if colecao_produtos is not None:
        return list(colecao_produtos.find({}, {"_id": 0}))
    if not os.path.exists(DB_FILE):
        return []
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def salvar_no_db(dados):
    if colecao_produtos is not None:
        colecao_produtos.delete_many({})
        if dados:
            colecao_produtos.insert_many(dados)
        return
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(dados, f, indent=4, ensure_ascii=False)

# --- INTELIGÊNCIA ARTIFICIAL (CLAUDE) PARA OTIMIZAR ANÚNCIOS ---
def otimizar_copy_com_ia(titulo_original: str, descricao_original: str) -> dict:
    if not cliente_ia:
        gatilho = random.choice(GATILHOS_TITULO)
        return {
            "titulo_ml": f"{titulo_original} {gatilho}"[:60],
            "titulo_shopee": f"[ENVIO IMEDIATO] {titulo_original}"[:100],
            "copy_olx_marketplace": f"🔥 {titulo_original}\n\n{descricao_original}\n\n✅ Produto novo com garantia\n🚚 Envio rápido para todo o Brasil\n💬 Chame no chat para fechar!"
        }
    try:
        prompt = f"""Você é um especialista em vendas e afiliados no Brasil.
Otimize o produto abaixo para vender muito no Mercado Livre, Shopee, OLX e Facebook Marketplace.
Título original: {titulo_original}
Descrição original: {descricao_original[:1000]}

Responda APENAS com um JSON válido neste formato exato:
{{
  "titulo_ml": "título SEO com no máximo 60 caracteres sem símbolos proibidos",
  "titulo_shopee": "título chamativo com palavras-chave até 100 caracteres",
  "copy_olx_marketplace": "texto persuasivo com emojis, benefícios e chamada para ação no WhatsApp/Chat"
}}"""
        resposta = cliente_ia.messages.create(
            model="claude-3-5-haiku-latest",
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}]
        )
        texto = resposta.content[0].text
        json_match = re.search(r"\{.*\}", texto, re.DOTALL)
        if json_match:
            return json.loads(json_match.group(0))
    except Exception as e:
        print(f"⚠️ Falha na IA, usando fallback: {e}")

    gatilho = random.choice(GATILHOS_TITULO)
    return {
        "titulo_ml": f"{titulo_original} {gatilho}"[:60],
        "titulo_shopee": f"[PRONTA ENTREGA] {titulo_original}"[:100],
        "copy_olx_marketplace": f"🔥 {titulo_original}\n\n{descricao_original}"
    }

# --- FUNÇÕES DA API OFICIAL DO MERCADO LIVRE ---
def extrair_id_item_do_link(url: str) -> str:
    padrao = re.search(r"MLB-?(\d+)", url, re.IGNORECASE)
    if padrao:
        return f"MLB{padrao.group(1)}"
    raise ValueError("Link do Mercado Livre inválido. Certifique-se de que contém MLB...")

def buscar_dados_publicos_api(id_item: str) -> dict:
    url = f"https://mercadolibre.com{id_item}"
    try:
        resposta = requests.get(url, timeout=10)
        if resposta.status_code == 200:
            dados = resposta.json()
            return {
                "preco": float(dados.get("price", 0)),
                "categoria": dados.get("category_id", "MLB1051"),
                "status": dados.get("status", "active"),
                "titulo": dados.get("title", ""),
                "permalink": dados.get("permalink", ""),
                "fotos": [pic.get("secure_url") or pic.get("url") for pic in dados.get("pictures", [])]
            }
    except Exception as e:
        print(f"Erro ao buscar item {id_item}: {e}")
    return {}

def buscar_descricao_oficial(id_item: str) -> str:
    url_desc = f"https://mercadolibre.com{id_item}/description"
    try:
        resposta = requests.get(url_desc, timeout=10)
        if resposta.status_code == 200:
            return resposta.json().get("plain_text", "")
    except Exception:
        pass
    return "Produto novo de alta qualidade com nota fiscal e garantia."

def atualizar_anuncio_na_plataforma(id_anuncio: str, novo_preco: float, pausar: bool = False):
    url_api = f"https://mercadolibre.com{id_anuncio}"
    headers = {"Authorization": f"Bearer {ML_ACCESS_TOKEN}", "Content-Type": "application/json"}
    payload = {"status": "paused"} if pausar else {"price": novo_preco, "status": "active"}
    try:
        resposta = requests.put(url_api, json=payload, headers=headers, timeout=10)
        return resposta.status_code == 200
    except Exception:
        return False

# --- ROTA 1: CLONAR E ANUNCIAR (DROPSHIPPING) ---
@router.post("/clonar-e-anunciar")
async def clonar_e_anunciar(link_origem: str, markup: float = 1.45):
    try:
        id_fornecedor = extrair_id_item_do_link(link_origem)
        info_fornecedor = buscar_dados_publicos_api(id_fornecedor)
        
        if not info_fornecedor or info_fornecedor["status"] != "active":
            raise HTTPException(status_code=400, detail="O produto de origem está pausado ou indisponível.")
            
        descricao_orig = buscar_descricao_oficial(id_fornecedor)
        copy_ia = otimizar_copy_com_ia(info_fornecedor["titulo"], descricao_orig)
        
        titulo_novo = copy_ia["titulo_ml"][:60]
        categoria_correta = info_fornecedor["categoria"]
        preco_custo = info_fornecedor["preco"]
        preco_revenda = round(preco_custo * markup, 2)
        fotos = info_fornecedor.get("fotos", [])
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Erro ao processar dados de origem: {str(e)}")

    payload_novo = {
        "title": titulo_novo,
        "category_id": categoria_correta,
        "price": preco_revenda,
        "currency_id": "BRL",
        "available_quantity": 5,
        "buying_mode": "buy_now",
        "listing_type_id": "bronze",
        "condition": "new",
        "pictures": [{"source": url} for url in fotos[:6] if url],
        "description": {"plain_text": descricao_orig}
    }

    url_api_ml = "https://mercadolibre.com"
    headers_api = {"Authorization": f"Bearer {ML_ACCESS_TOKEN}", "Content-Type": "application/json"}
    resposta_api = requests.post(url_api_ml, json=payload_novo, headers=headers_api, timeout=10)

    id_novo = "NAO_PUBLICADO_ML"
    if resposta_api.status_code == 201:
        id_novo = resposta_api.json()['id']
        db = carregar_db()
        db.append({
            "id_anuncio_meu": id_novo,
            "id_fornecedor": id_fornecedor,
            "link_fornecedor": link_origem,
            "preco_custo_original": preco_custo,
            "markup": markup,
            "titulo": titulo_novo
        })
        salvar_no_db(db)

    return {
        "status": "sucesso" if id_novo != "NAO_PUBLICADO_ML" else "kit_gerado_sem_token_ml",
        "mercado_livre": {
            "id_anuncio": id_novo,
            "titulo": titulo_novo,
            "preco_venda": preco_revenda,
            "categoria": categoria_correta
        },
        "kit_shopee_olx_marketplace": {
            "titulo_shopee": copy_ia["titulo_shopee"],
            "texto_olx_facebook": copy_ia["copy_olx_marketplace"],
            "preco_sugerido": preco_revenda,
            "imagens": fotos[:6]
        }
    }

# --- ROTA 2: AGENTE AUTÔNOMO DE AFILIADO MERCADO LIVRE ---
def gerar_link_afiliado_ml(url_produto: str) -> str:
    url_limpa = url_produto.split("?")[0].split("#")[0]
    separador = "&" if "?" in url_limpa else "?"
    return f"{url_limpa}{separador}{ML_AFILIADO_TAG}"

@router.post("/afiliado/cacar-e-criar-campanha")
async def agente_afiliado_autonomo(termo_ou_link: str, limite: int = 3):
    """
    Agente Autônomo de Afiliado:
    - Envie um LINK do ML: extrai os dados, gera seu link de afiliado e cria posts prontos.
    - Envie um TERMO (ex: 'smartwatch'): busca os campeões de venda do ML e monta a campanha sozinho!
    """
    produtos_encontrados = []

    if "mercadolivre.com" in termo_ou_link or "MLB" in termo_ou_link.upper():
        id_item = extrair_id_item_do_link(termo_ou_link)
        info = buscar_dados_publicos_api(id_item)
        if info:
            produtos_encontrados.append({
                "id": id_item,
                "titulo": info["titulo"],
                "preco": info["preco"],
                "link_original": info.get("permalink") or termo_ou_link,
                "foto": info["fotos"][0] if info.get("fotos") else ""
            })
    else:
        url_busca = f"https://mercadolibre.com{termo_ou_link}&sort=sold_quantity_desc&limit={limite}"
        res = requests.get(url_busca, timeout=10)
        if res.status_code == 200:
            for item in res.json().get("results", []):
                produtos_encontrados.append({

# --- FÁBRICA AUTÔNOMA DE 3 REELS POR DIA (NICHOS ESCOLHIDOS) ---
import criador_reels

NICHOS_REELS = [
    "utilidades domesticas cozinha organizador",
    "eletronicos gadgets fone bluetooth smartwatch",
    "oferta relampago achadinhos casa"
]

@router.post("/afiliado/gerar-e-postar-reels")
async def executar_postagem_reels_autonoma(nicho_forcado: str = ""):
    nicho = nicho_forcado if nicho_forcado else random.choice(NICHOS_REELS)
    url_busca = f"https://mercadolibre.com{nicho}&sort=sold_quantity_desc&limit=10"
    res = requests.get(url_busca, timeout=10)
    if res.status_code != 200:
        raise HTTPException(status_code=500, detail="Falha ao buscar produtos de alto giro no Mercado Livre.")

    resultados = res.json().get("results", [])
    escolhido = None
    for item in resultados:
        # Evita repetir produto já postado se MongoDB estiver ativo
        if colecao_produtos is not None:
            ja_postado = colecao_produtos.find_one({"id_reels_postado": item["id"]})
            if ja_postado:
                continue
        escolhido = item
        break

    if not escolhido and resultados:
        escolhido = resultados[0]

    info_detalhada = buscar_dados_publicos_api(escolhido["id"])
    fotos = info_detalhada.get("fotos") or [escolhido.get("thumbnail", "").replace("-I.jpg", "-O.jpg")]
    link_afiliado = gerar_link_afiliado_ml(escolhido["permalink"])

    produto_dados = {
        "id": escolhido["id"],
        "titulo": escolhido["title"],
        "preco": float(escolhido["price"]),
        "fotos": fotos[:3]
    }

    roteiro = f"Olha esse achado incrível no Mercado Livre! {produto_dados['titulo'][:60]}. Saindo por apenas {produto_dados['preco']:.2f} reais com entrega rápida. Corre e garante o seu no link dos comentários ou na bio!"
    legenda = f"🔥 ACHADO DO DIA! {produto_dados['titulo']}\n\n💰 Apenas R$ {produto_dados['preco']:.2f}\n✅ Compra garantida no Mercado Livre!\n\n👇 LINK NOS COMENTÁRIOS E NA BIO!\n🔗 {link_afiliado}\n\n#achadinhos #mercadolivre #ofertas #promocao #casa #eletronicos"

    if cliente_ia:
        try:
            prompt = f"""Crie um roteiro falado de 12 segundos (máx 35 palavras, sem emojis) e uma legenda para Reels/TikTok vendendo:
Produto: {produto_dados['titulo']}
Preço: R$ {produto_dados['preco']:.2f}
Link: {link_afiliado}
Responda em JSON: {{"roteiro": "...", "legenda": "..."}}"""
            ia_res = cliente_ia.messages.create(
                model="claude-3-5-haiku-latest",
                max_tokens=400,
                messages=[{"role": "user", "content": prompt}]
            )
            match = re.search(r"\{.*\}", ia_res.content[0].text, re.DOTALL)
            if match:
                dados_ia = json.loads(match.group(0))
                roteiro = dados_ia.get("roteiro", roteiro)
                legenda = dados_ia.get("legenda", legenda)
        except Exception:
            pass

    video_info = await criador_reels.gerar_video_reels(produto_dados, roteiro)
    if not video_info:
        raise HTTPException(status_code=500, detail="Erro ao renderizar o vídeo Reels.")

    status_redes = criador_reels.publicar_nas_redes(
        video_info["url_publica"],
        video_info["caminho_local"],
        legenda
    )

    if colecao_produtos is not None:
        colecao_produtos.insert_one({
            "id_reels_postado": escolhido["id"],
            "titulo": produto_dados["titulo"],
            "link_afiliado": link_afiliado,
            "video_url": video_info["url_publica"]
        })

    return {
        "status": "reels_gerado",
        "nicho_usado": nicho,
        "produto": produto_dados["titulo"],
        "preco": produto_dados["preco"],
        "link_afiliado": link_afiliado,
        "video_pronto_url": video_info["url_publica"],
        "publicacao_redes": status_redes
    }
