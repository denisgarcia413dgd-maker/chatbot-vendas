from pydantic import BaseModel, Field, HttpUrl


class ProdutoMonitorado(BaseModel):
    id_anuncio_meu: str = Field(..., min_length=1)       # ID do seu anúncio criado (ex: MLB987654321)
    id_fornecedor: str = Field(..., min_length=1)        # ID do anúncio do concorrente/fornecedor (ex: MLB12345678)
    link_fornecedor: HttpUrl                             # URL completa do fornecedor
    preco_custo_original: float = Field(..., gt=0)       # Preço cobrado pelo fornecedor no dia da clonagem
    markup: float = Field(..., gt=0)                     # Margem multiplicadora de lucro

