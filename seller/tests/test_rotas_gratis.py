"""Rotas grátis: respondem sem pedir pagamento."""

from .conftest import PAY_TO


def test_saude(cliente):
    assert cliente.get("/saude").json() == {"status": "ok"}


def test_ofertas_e_gratis_e_anuncia_os_precos(cliente, facilitador):
    resposta = cliente.get("/ofertas")

    assert resposta.status_code == 200
    corpo = resposta.json()
    precos = {p["id"]: p["preco_usdc"] for p in corpo["produtos"]}
    assert precos == {
        "cotacao-economica": "0.01",
        "cotacao-expressa": "0.03",
        "historico-pontualidade": "0.02",
    }
    assert corpo["pagar_para"] == PAY_TO
    assert facilitador.chamadas == []  # rota grátis nem fala com o facilitador


def test_ofertas_nao_entrega_numeros_exatos(cliente):
    # O resumo grátis tem faixas; preço e prazo exatos só pagando.
    texto = cliente.get("/ofertas").text
    assert "preco_frete_brl" not in texto
    assert "no_prazo_pct" not in texto


def test_ofertas_publica_cobertura_e_atualizacao(cliente):
    produtos = {p["id"]: p for p in cliente.get("/ofertas").json()["produtos"]}

    # Fortaleza só é atendida pela Expresso Princesa; São Paulo, só pela Jato Log.
    assert "Fortaleza" in produtos["cotacao-expressa"]["cobertura_origens"]
    assert all(p["atualizacao"] for p in produtos.values())
