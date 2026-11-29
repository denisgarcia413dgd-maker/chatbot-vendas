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
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MONGO_URI = os.environ.get("MONGO_URI", "")

GATILHOS_TITULO = ["Envio Rápido", "Original", "Novo Nfe", "Pronta Entrega", "Oferta Do Dia", "Garanta O Seu"]
DB_FILE = "banco_dados.json"

# --- CONEXÃO INTELIGENTE COM BANCO (MongoDB na Nuvem ou JSON Local de Fallback) ---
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
        prompt = f"""Você é um especialista em vendas de dropshipping no Brasil.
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

# --- FUNÇÕES DA API OFICIAL DO MERCADO LIVRE (CORRIGIDAS) ---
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

# --- ROTA PRINCIPAL: CLONA, OTIMIZA COM IA, PUBLICA NO ML E GERA KIT SHOPEE/OLX/MARKETPLACE ---
@router.post("/clonar-e-anunciar")
async def clonar_e_anunciar(link_origem: str, markup: float = 1.45):
    print(f"\n🤖 [Robô] Analisando link de origem para clonagem autônoma...")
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
        
        # Pega fotos direto da API oficial (muito mais confiável que scraping)
        fotos = info_fornecedor.get("fotos", [])
        if not fotos:
            headers = {"User-Agent": "Mozilla/5.0"}
            res_html = requests.get(link_origem, headers=headers, timeout=10)
            soup = BeautifulSoup(res_html.text, 'html.parser')
            fotos = [img.get('data-zoom') or img.get('src') for img in soup.find_all('img', {'class': re.compile(r'.*ui-pdp-gallery__figure__image.*')})]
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

    # Retorna também o pacote pronto para publicar na Shopee, OLX e Facebook Marketplace!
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
        },
        "aviso_ml": None if resposta_api.status_code == 201 else resposta_api.text
    }

# --- ROTINA AUTÔNOMA CHAMADA PELO AGENDADOR DO APLICATIVO.PY ---
def rotina_auditoria_de_cenario():
    print("\n🔄 [Timer Ativo] Iniciando checagem cíclica de segurança dos anúncios...")
    produtos = carregar_db()
    if not produtos:
        print("[Timer] Nenhum anúncio cadastrado para monitoramento ainda.")
        return

    alterou = False
    for p in produtos:
        info_atual_fornecedor = buscar_dados_publicos_api(p["id_fornecedor"])
        if not info_atual_fornecedor or info_atual_fornecedor["status"] != "active":
            print(f"🚨 [Alerta] Fornecedor de {p['id_anuncio_meu']} pausou ou sumiu! Pausando seu anúncio.")
            atualizar_anuncio_na_plataforma(p["id_anuncio_meu"], 0, pausar=True)
            continue
            
        preco_real_agora = info_atual_fornecedor["preco"]
        if preco_real_agora > p["preco_custo_original"]:
# --- ADICIONE AO FINAL DO SEU AI.PY ---
AFILIADO_TAG = os.environ.get("ML_AFILIADO_TAG", "SEU_CODIGO_DE_AFILIADO") # Ex: matt_tool=123456&matt_word=seu_usuario

def gerar_link_afiliado_ml(url_produto: str) -> str:
    """Anexa seus parâmetros oficiais de afiliado do Mercado Livre ao link limpo."""
    url_limpa = url_produto.split("?")[0].split("#")[0]
    separador = "&" if "?" in url_limpa else "?"
    return f"{url_limpa}{separador}{AFILIADO_TAG}"

@router.post("/afiliado/caçar-e-criar-campanha")
async def agente_afiliado_autonomo(termo_ou_link: str, limite: int = 3):
    """
    Agente Autônomo de Afiliado:
    - Se você enviar um LINK do ML: ele extrai os dados, gera seu link de afiliado e cria posts prontos.
    - Se você enviar um TERMO (ex: 'smartwatch'): ele busca os mais vendidos do ML e monta a campanha sozinho!
    """
    produtos_encontrados = []

    # Caso 1: Você enviou um link específico
    if "mercadolivre.com" in termo_ou_link or "MLB" in termo_ou_link.upper():
        id_item = extrair_id_item_do_link(termo_ou_link)
        info = buscar_dados_publicos_api(id_item)
        if info:
            produtos_encontrados.append({
                "id": id_item,
                "titulo": info["titulo"],
                "preco": info["preco"],
                "link_original": termo_ou_link,
                "foto": info["fotos"][0] if info.get("fotos") else ""
            })
    # Caso 2: Você enviou uma palavra-chave e o Agente caça sozinho os campeões de venda!
    else:
        url_busca = f"https://mercadolibre.com{termo_ou_link}&sort=sold_quantity_desc&limit={limite}"
        res = requests.get(url_busca, timeout=10)
        if res.status_code == 200:
            for item in res.json().get("results", []):
                produtos_encontrados.append({
                    "id": item["id"],
                    "titulo": item["title"],
                    "preco": item["price"],
                    "link_original": item["permalink"],
                    "foto": item.get("thumbnail", "").replace("-I.jpg", "-O.jpg")
                })

    if not produtos_encontrados:
        raise HTTPException(status_code=404, detail="Nenhum produto encontrado para gerar campanha.")

    campanhas_prontas = []
    for prod in produtos_encontrados:
        link_comissao = gerar_link_afiliado_ml(prod["link_original"])
        
        # IA Claude cria a abordagem de venda para WhatsApp, Grupos, OLX e Marketplace
        copy_whatsapp = f"🔥 *ACHADO DO DIA NO MERCADO LIVRE!* 🔥\n\n📦 *{prod['titulo']}*\n💰 Por apenas: *R$ {prod['preco']:.2f}*\n\n✅ Compra 100% segura e entrega rápida!\n👇 *Garanta o seu aqui:*\n{link_comissao}"
        
        if cliente_ia:
            try:
                prompt = f"""Você é um top afiliado do Mercado Livre. Crie uma mensagem curta, urgente e persuasiva para WhatsApp/Grupos de Ofertas e Facebook Marketplace vendendo este produto:
Produto: {prod['titulo']}
Preço: R$ {prod['preco']:.2f}
Link de compra: {link_comissao}
Use emojis estratégicos, destaque o custo-benefício e inclua o link exatamente como foi passado."""
                resp = cliente_ia.messages.create(
                    model="claude-3-5-haiku-latest",
                    max_tokens=300,
                    messages=[{"role": "user", "content": prompt}]
                )
                copy_whatsapp = resp.content.text.strip()
            except Exception:
                pass

        campanhas_prontas.append({
            "produto": prod["titulo"],
            "preco": prod["preco"],
            "foto": prod["foto"],
            "link_afiliado": link_comissao,
            "post_pronto_whatsapp_grupos": copy_whatsapp
        })

    return {
        "status": "campanhas_geradas",
        "total": len(campanhas_prontas),
        "campanhas": campanhas_prontas
    }
