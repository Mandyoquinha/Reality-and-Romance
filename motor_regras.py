from datetime import datetime
import random
import re

ATRIBUTOS_PADRAO = [
    "Sedução",
    "Carisma",
    "Estratégia",
    "Persuasão",
    "Frieza",
    "Drama",
]

PONTOS_INICIAIS = 15
MIN_INICIAL = 1
MAX_INICIAL = 6
MAX_ATRIBUTO = 10

ETAPAS_SEMANA = [
    "Prova do Líder & VIP/Xepa",
    "Convivência & Prova do Anjo",
    "Festa da Semana",
    "Confessionário & Paredão",
    "Jogo da Discórdia & Eliminação",
]

COMODOS = [
    "Sala de Estar",
    "Cozinha",
    "Piscina",
    "Quarto VIP",
    "Quarto Xepa",
    "Academia",
    "Área Externa / Jardim",
    "Festa",
    "Confessionário",
]


def slug_save(nome: str) -> str:
    limpo = re.sub(r"[^a-zA-Z0-9_-]+", "_", nome.strip().lower()).strip("_")
    return limpo or f"save_{random.randint(1000, 9999)}"


def classificar_termometro(valor: int) -> dict:
    valor = max(-100, min(100, int(valor)))
    if valor >= 70:
        return {"faixa": "Queridinho(a) / Fenómeno", "cor": "#22c55e"}
    if valor >= 25:
        return {"faixa": "Em Alta / Bem Quisto(a)", "cor": "#84cc16"}
    if valor >= -24:
        return {"faixa": "Morno(a) / Em Cima do Muro", "cor": "#eab308"}
    if valor >= -69:
        return {"faixa": "Polémico(a) / Vilão(ã)", "cor": "#f97316"}
    return {"faixa": "Alta Rejeição / Em Risco", "cor": "#ef4444"}


def validar_ficha_inicial(atributos: dict) -> tuple[bool, str]:
    if set(atributos.keys()) != set(ATRIBUTOS_PADRAO):
        return False, "Os atributos devem corresponder exatamente aos 6 atributos do jogo."

    total = 0
    for nome, pontos in atributos.items():
        if not isinstance(pontos, int):
            return False, f"O valor de '{nome}' tem de ser um número inteiro."
        if pontos < MIN_INICIAL or pontos > MAX_INICIAL:
            return (
                False,
                f"Na criação, '{nome}' deve ficar entre {MIN_INICIAL} e {MAX_INICIAL} pontos.",
            )
        total += pontos

    if total != PONTOS_INICIAIS:
        return (
            False,
            f"Deves distribuir exatamente {PONTOS_INICIAIS} pontos (usaste {total}).",
        )

    return True, "Ficha válida!"


def adicionar_pontos_evolucao(estado: dict, aumentos: dict) -> tuple[bool, str]:
    ficha = estado["personagem"]["ficha"]
    pe_disponiveis = estado["personagem"]["pontos_evolucao"]
    total_pedido = 0

    for nome, ganho in aumentos.items():
        if nome not in ficha:
            return False, f"Atributo desconhecido: {nome}."
        if not isinstance(ganho, int) or ganho < 0:
            return False, "Só é permitido adicionar valores inteiros positivos (0 ou mais)."
        if ficha[nome] + ganho > MAX_ATRIBUTO:
            return False, f"'{nome}' não pode ultrapassar o máximo de {MAX_ATRIBUTO} pontos."
        total_pedido += ganho

    if total_pedido > pe_disponiveis:
        return False, f"Tens apenas {pe_disponiveis} Ponto(s) de Evolução disponível(is)."

    for nome, ganho in aumentos.items():
        ficha[nome] += ganho

    estado["personagem"]["pontos_evolucao"] -= total_pedido
    return True, "Pontos adicionados com sucesso!"


def rolar_teste_atributo(valor_atributo: int, dificuldade: int = 10) -> dict:
    dado = random.randint(1, 10)
    total = dado + int(valor_atributo)
    sucesso = total >= dificuldade
    return {
        "dado": dado,
        "atributo": int(valor_atributo),
        "total": total,
        "dificuldade": dificuldade,
        "sucesso": sucesso,
    }


def criar_novo_estado(personagem_dados: dict, elenco: list[dict], save_id: str | None = None) -> dict:
    valido, msg = validar_ficha_inicial(personagem_dados["ficha"])
    if not valido:
        raise ValueError(msg)

    sid = slug_save(save_id or f"{personagem_dados['nome']}_{random.randint(100, 999)}")
    comodo_inicial = "Sala de Estar"

    return {
        "save_id": sid,
        "criado_em": datetime.now().isoformat(timespec="seconds"),
        "ultima_atualizacao": datetime.now().isoformat(timespec="seconds"),
        "temporada": {
            "semana": 1,
            "dia": 1,
            "indice_etapa": 0,
            "etapa_atual": ETAPAS_SEMANA[0],
            "comodo_atual": comodo_inicial,
            "lider": None,
            "anjo": None,
            "emparedados": [],
            "voto_jogadora": None,
            "eliminados": [],
        },
        "personagem": {
            "nome": personagem_dados["nome"].strip(),
            "idade": int(personagem_dados["idade"]),
            "profissao": personagem_dados["profissao"].strip(),
            "cidade": personagem_dados["cidade"].strip(),
            "segredo": personagem_dados["segredo"].strip(),
            "estilo_jogo": personagem_dados["estilo_jogo"].strip(),
            "ficha": dict(personagem_dados["ficha"]),
            "ficha_bloqueada": True,
            "pontos_evolucao": 0,
            "termometro_publico": 0,
            "grupo": "Xepa",
            "marcas": [],  # Ex: [{"autor": "Rafael", "tipo": "positiva", "titulo": "Olhar cúmplice", "detalhe": "..."}]
        },
        "elenco": elenco,
        "memoria_eventos": [],
        "historico_cena": [],
    }


def registrar_marca(estado: dict, autor: str, tipo: str, titulo: str, detalhe: str = "") -> None:
    """Adiciona ou atualiza uma marca positiva ou negativa deixada por um participante no jogador."""
    if not autor or not titulo:
        return
    tipo_norm = "negativa" if str(tipo).lower().startswith("neg") else "positiva"
    marcas = estado["personagem"].setdefault("marcas", [])

    for m in marcas:
        if m["autor"].lower() == autor.strip().lower() and m["titulo"].lower() == titulo.strip().lower():
            m["tipo"] = tipo_norm
            if detalhe:
                m["detalhe"] = detalhe.strip()
            return

    marcas.append(
        {
            "autor": autor.strip(),
            "tipo": tipo_norm,
            "titulo": titulo.strip(),
            "detalhe": detalhe.strip(),
        }
    )
    if len(marcas) > 18:
        del marcas[0]


def ajustar_termometro(estado: dict, delta: int, motivo: str = "") -> int:
    atual = estado["personagem"]["termometro_publico"]
    novo = max(-100, min(100, atual + int(delta)))
    estado["personagem"]["termometro_publico"] = novo
    if motivo:
        estado["memoria_eventos"].append(f"[Termômetro {delta:+d} -> {novo}] {motivo}")
    return novo