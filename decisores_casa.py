"""Cérebro dos participantes: traços de personalidade, provas, Paredão, votos e bastidores."""
import random
import unicodedata

TRACOS_DEFINICAO = {
    "Estrategista": ["estrateg", "analit", "frio", "calcul", "raciocin", "leitura de jogo", "articul", "imprevisivel nas votacoes", "difil de enganar", "dificil de enganar"],
    "Competitivo": ["competitiv", "disput", "vencer", "vitor", "sobreviv", "jogo a seu favor"],
    "Leal": ["leal", "lealdade", "protetor", "defend", "firme", "confianca", "acolhedor"],
    "Sedutor": ["sedut", "charme", "charm", "magnet", "provoc", "olhar", "quimica", "flert"],
    "Dramatico": ["dramat", "teatral", "expansiv", "espontane", "intens", "sensual"],
    "Ciumento": ["ciume", "posse", "celos"],
    "Fofoqueiro": ["fofoq", "observa", "observador", "ouvinte", "anota", "bastidor", "escuta", "secretos de todo mundo"],
    "Reservado": ["reservado", "discret", "calmo", "quieto", "misterios"],
    "Carismatico": ["carism", "simpatic", "amigavel", "social", "animado", "divertid", "descontraid", "bom ouvinte"],
    "Arrogante": ["vaidoso", "arrog", "superior", "narcis", "por cima"],
}

NEUTRO = ["Intenso"]


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")


def extrair_tracos(personalidade: str) -> list[str]:
    texto = _normalizar(personalidade)
    pontuacoes = {}
    for traco, palavras in TRACOS_DEFINICAO.items():
        acertos = sum(1 for p in palavras if p in texto)
        if acertos:
            pontuacoes[traco] = acertos
    if not pontuacoes:
        return list(NEUTRO)
    ordenados = sorted(pontuacoes.items(), key=lambda kv: (-kv[1], list(TRACOS_DEFINICAO).index(kv[0])))
    return [traco for traco, _ in ordenados[:3]]


def _tracos_de(p: dict) -> set:
    return set(p.get("tracos") or [])


def peso_prova(p: dict) -> float:
    peso = 1.0
    tr = _tracos_de(p)
    if "Competitivo" in tr:
        peso += 0.5
    if "Estrategista" in tr:
        peso += 0.3
    if "Sedutor" in tr:
        peso += 0.1
    peso += max(-0.4, min(0.4, int(p.get("reputacao", 0) or 0) / 150))
    if p.get("grupo") == "VIP":
        peso += 0.15
    peso += random.uniform(0, 0.9)
    return peso


def peso_prova_jogadora(ficha: dict, grupo: str = "Xepa") -> float:
    peso = 1.0
    peso += (int(ficha.get("Estratégia", 1)) + int(ficha.get("Carisma", 1)) + int(ficha.get("Persuasão", 1))) / 20
    if grupo == "VIP":
        peso += 0.15
    peso += random.uniform(0, 0.9)
    return peso


def escolher_vencedor(pesos: dict[str, float]) -> str:
    nomes = list(pesos.keys())
    total = sum(max(0.05, pesos[n]) for n in nomes)
    sorte = random.uniform(0, total)
    acum = 0.0
    for n in nomes:
        acum += max(0.05, pesos[n])
        if sorte <= acum:
            return n
    return nomes[-1]


def _ativos(estado: dict) -> list[dict]:
    return [p for p in estado.get("elenco", []) if p.get("ativo", True)]


def _eh_jogadora(estado: dict, nome: str) -> bool:
    return nome.strip().lower() == estado["personagem"]["nome"].strip().lower()


def anjo_protege(estado: dict) -> str | None:
    t = estado["temporada"]
    anjo = t.get("anjo")
    pesos = {}
    for p in _ativos(estado):
        if p["nome"] == anjo or p["nome"] == t.get("lider") or p.get("imune"):
            continue
        pesos[p["nome"]] = 1.0 + max(0, int(p.get("reputacao", 0) or 0)) / 120 + random.uniform(0, 0.8)
        rel = (p.get("relacoes") or {}).get(anjo or "", 0)
        pesos[p["nome"]] += max(-0.5, min(1.0, rel / 80))
    nome_jog = estado["personagem"]["nome"]
    pesos[nome_jog] = (
        1.0
        + max(0, int(estado["personagem"].get("termometro_publico", 0))) / 60
        + random.uniform(0, 0.8)
    )
    return escolher_vencedor(pesos)


def escolha_do_lider(estado: dict) -> str | None:
    t = estado["temporada"]
    lider = t.get("lider")
    tr_lider = set()
    for p in estado.get("elenco", []):
        if p["nome"] == lider:
            tr_lider = _tracos_de(p)
    pesos = {}
    for p in _ativos(estado):
        if p["nome"] == lider or p.get("imune"):
            continue
        peso = 1.0
        rep = int(p.get("reputacao", 0) or 0)
        peso += max(0.0, rep) / 40
        if "Estrategista" in tr_lider:
            peso += rep / 60
        if "Ciumento" in tr_lider:
            rel = (p.get("relacoes") or {}).get(lider or "", 0)
            peso += max(0.0, -rel) / 60
        peso += random.uniform(0, 0.8)
        pesos[p["nome"]] = peso
    if not _eh_jogadora(estado, lider or ""):
        pesos[estado["personagem"]["nome"]] = 1.0 + max(0.0, -int(estado["personagem"].get("termometro_publico", 0))) / 50 + random.uniform(0, 0.8)
    if not pesos:
        return None
    return escolher_vencedor(pesos)


def _protecao(estado: dict, p: dict) -> float:
    if _eh_jogadora(estado, p["nome"]):
        return int(estado["personagem"].get("termometro_publico", 0)) / 40 + random.uniform(0, 0.6)
    return int(p.get("reputacao", 0) or 0) / 40 + random.uniform(0, 0.6)


def formar_paredao(estado: dict) -> list[str]:
    t = estado["temporada"]
    elegiveis = [
        p for p in _ativos(estado)
        if p["nome"] != t.get("lider") and not p.get("imune")
    ]
    indicados = []
    if t.get("lider"):
        ind = escolha_do_lider(estado)
        if ind and ind not in indicados:
            indicados.append(ind)
    resto = sorted(
        (p for p in elegiveis if p["nome"] not in indicados),
        key=lambda p: _protecao(estado, p),
    )
    for p in resto:
        if len(indicados) >= 3:
            break
        indicados.append(p["nome"])
    return indicados[:3]


def _peso_voto(estado: dict, votante: dict, alvo: dict) -> float:
    peso = 1.0
    nome_alvo = alvo["nome"]
    rep_alvo = int(alvo.get("reputacao", 0) or 0) if not _eh_jogadora(estado, nome_alvo) else int(estado["personagem"].get("termometro_publico", 0)) // 2

    rel = (votante.get("relacoes") or {}).get(nome_alvo, 0)
    peso += max(-1.0, min(1.5, -rel / 60))

    tr = _tracos_de(votante)
    if "Estrategista" in tr:
        emparedados = estado["temporada"].get("emparedados") or []
        reps = [
            int(estado["personagem"].get("termometro_publico", 0)) // 2
            if _eh_jogadora(estado, e)
            else int(next((x.get("reputacao", 0) for x in estado["elenco"] if x["nome"] == e), 0))
            for e in emparedados
        ]
        peso += 0.8 if rep_alvo >= max(reps, default=0) else -0.3
    if "Leal" in tr and rel > 20:
        peso -= 0.5
    if "Dramatico" in tr:
        peso += random.uniform(-0.3, 0.5)

    if _eh_jogadora(estado, nome_alvo):
        peso += max(0.0, (60 - int(votante.get("alianca", 0))) / 60) * 0.8
        peso += max(0.0, -int(estado["personagem"].get("termometro_publico", 0))) / 100 * 0.6

    peso += max(0.0, (40 - min(40, rep_alvo)) / 40) * 0.7
    peso += random.uniform(0, 0.8)
    return peso


def voto_da_casa(estado: dict) -> dict:
    t = estado["temporada"]
    emparedados = list(t.get("emparedados") or [])
    ativos = _ativos(estado)
    nomes_jog = {estado["personagem"]["nome"].strip().lower()}

    if not emparedados:
        return {"votos": {}, "detalhe": [], "eliminado": None, "jogadora_no_paredao": False}

    votantes = [p for p in ativos if p["nome"].lower() not in {e.lower() for e in emparedados}]
    contagem = {e: 0 for e in emparedados}
    detalhe = []

    alvo_obj = {e.lower(): next((p for p in ativos if p["nome"].lower() == e.lower()), None) for e in emparedados}
    for votante in votantes:
        opcoes = [alvo_obj[e.lower()] for e in emparedados if alvo_obj.get(e.lower())]
        if not opcoes:
            continue
        pesos = {o["nome"]: _peso_voto(estado, votante, o) for o in opcoes}
        escolhido = escolher_vencedor(pesos)
        contagem[escolhido] = contagem.get(escolhido, 0) + 1
        detalhe.append(f"{votante['nome']} votou em {escolhido}")

    voto_jog = (t.get("voto_jogadora") or "").strip()
    jogadora_no_paredao = any(_eh_jogadora(estado, e) for e in emparedados)
    if voto_jog and voto_jog.lower() in contagem and not jogadora_no_paredao:
        contagem[voto_jog] = contagem.get(voto_jog, 0) + 1
        detalhe.append(f"{estado['personagem']['nome']} (você) votou em {voto_jog}")

    candidatos = [e for e in emparedados if e.lower() not in nomes_jog]
    eliminado = None
    if candidatos:
        max_votos = max(contagem.get(e, 0) for e in candidatos)
        empatados = [e for e in candidatos if contagem.get(e, 0) == max_votos]
        eliminado = random.choice(empatados)

    return {
        "votos": contagem,
        "detalhe": detalhe,
        "eliminado": eliminado,
        "jogadora_no_paredao": jogadora_no_paredao,
    }


def ajustar_relacao_npc(elenco: list[dict], de: str, para: str, delta: int) -> None:
    if not de or not para or de.strip().lower() == para.strip().lower():
        return
    a = next((p for p in elenco if p["nome"].strip().lower() == de.strip().lower()), None)
    b = next((p for p in elenco if p["nome"].strip().lower() == para.strip().lower()), None)
    if not a or not b:
        return
    val = max(-100, min(100, int(delta)))
    ra = a.setdefault("relacoes", {})
    rb = b.setdefault("relacoes", {})
    ra[b["nome"]] = max(-100, min(100, int(ra.get(b["nome"], 0)) + val))
    rb[a["nome"]] = max(-100, min(100, int(rb.get(a["nome"], 0)) + val))


_TEMPLATE_BASTIDOR = {
    "fofoca": (
        "{a} puxa {b} para um canto e baixa o tom, mas as câmeras captam tudo:\n\n"
        "— \"Você já reparou no jogo de {protagonista}? Não é à toa que {a} tem o olho clínico...\" "
        "sussurra {a}, com aquele meio sorriso de quem guardou a carta para o momento certo.\n\n"
        "— \"Cuidado, {b}... {protagonista} ouve mais do que parece\" — responde {b}, olhando direto para a câmera."
    ),
    "flerte": (
        "O clima muda quando {a} se aproxima de {b} na {local}:\n\n"
        "— \"Assim de perto você até fica perigoso(a)...\" provoca {a}, invadindo o espaço com um sorriso de canto.\n\n"
        "— \"Perigoso é o jogo, {a}. E eu gosto de jogo\" — {b} rebate sem desviar o olhar, deixando a tensão no ar."
    ),
    "treta": (
        "A conversa entre {a} e {b} esquenta rápido:\n\n"
        "— \"Você acha que pode continuar pisando em ovos nessa casa inteira?\" — {a} cruza os braços, implacável.\n\n"
        "— \"Eu Acho é que quem vive de Aparência some na primeira votação\" — {b} retruca, e a casa inteira prende a respiração."
    ),
    "alianca": (
        "{a} e {b} fecham um pacto de silêncio na {local}:\n\n"
        "— \"Ninguém de fora entra no nosso jogo. Até o fim.\" — diz {a}, estendendo a mão.\n\n"
        "— \"Fechado. Mas se um de nós virar alvo, o outro sai junto\" — {b} aperta a mão, calculando cada palavra."
    ),
    "traicao": (
        "Longe de {b}, {a} solta para quem quiser ouvir:\n\n"
        "— \"Achava que éramos parceiros... mas todo mundo tem um preço, né?\" — o tom de {a} é frio, calculado.\n\n"
        "Na {local}, a notícia corre rápido: as peças da casa começam a se mover."
    ),
    "jogo": (
        "{a} reúne {b} e a protagonista para uma rodada de decisões:\n\n"
        "— \"A casa muda a cada escolha. A pergunta é: de que lado você quer estar amanhã?\" — {a} olha nos olhos de {protagonista}.\n\n"
        "— \"Depois da gente ver o jogo se desenrolar\" — responde {b}, pesado entre a sinceridade e a estratégia."
    ),
}

_PESOS_EVENTO = {
    "fofoca": 2, "flerte": 2, "treta": 2, "alianca": 2, "traicao": 1, "jogo": 1,
}


def evento_bastidor_autonomo(estado: dict) -> dict:
    ativos = _ativos(estado)
    if len(ativos) < 2:
        return {
            "narracao": "A casa está silenciosa, com poucos participantes restantes observando os próximos passos.",
            "movimentos_elenco": [],
            "ajustes_elenco": [],
            "relacoes_npc": [],
            "nova_marca": None,
            "resumo_memoria": "Momento silencioso na casa.",
        }

    traco_casa = set()
    for p in ativos:
        traco_casa |= _tracos_de(p)

    pesos = {}
    for tipo, base in _PESOS_EVENTO.items():
        peso = float(base)
        if tipo == "fofoca" and "Fofoqueiro" in traco_casa:
            peso += 2
        if tipo == "flerte" and "Sedutor" in traco_casa:
            peso += 2
        if tipo == "treta" and ({"Dramatico", "Ciumento", "Arrogante"} & traco_casa):
            peso += 2
        if tipo == "alianca" and ({"Estrategista", "Leal"} & traco_casa):
            peso += 2
        if tipo == "traicao":
            for p in ativos:
                if any(v < -20 for v in (p.get("relacoes") or {}).values()):
                    peso += 1.5
                    break
        pesos[tipo] = peso

    tipo = escolher_vencedor(pesos)

    nomes = [p["nome"] for p in ativos]
    sedutores = [p for p in ativos if "Sedutor" in _tracos_de(p)]
    estrategistas = [p for p in ativos if "Estrategista" in _tracos_de(p)]
    dramaticos = [p for p in ativos if _tracos_de(p) & {"Dramatico", "Ciumento", "Arrogante"}]

    if tipo == "flerte" and sedutores:
        a = random.choice(sedutores)
        b = random.choice([p for p in ativos if p["nome"] != a["nome"]])
    elif tipo == "treta" and dramaticos:
        a = random.choice(dramaticos)
        b = random.choice([p for p in ativos if p["nome"] != a["nome"]])
    elif tipo == "alianca" and estrategistas:
        a = random.choice(estrategistas)
        b = random.choice([p for p in ativos if p["nome"] != a["nome"]])
    else:
        a, b = random.sample(ativos, 2)

    local = a.get("local", "Cozinha")
    if b.get("local") != local:
        b["local"] = local
    protagonista = estado["personagem"]["nome"]
    texto = _TEMPLATE_BASTIDOR[tipo].format(a=a["nome"], b=b["nome"], local=local, protagonista=protagonista)

    relacoes_npc = []
    ajustes = []
    marca = None
    delta = {"fofoca": -6, "flerte": 8, "treta": -12, "alianca": 10, "traicao": -10, "jogo": 4}[tipo]
    ajustar_relacao_npc(estado["elenco"], a["nome"], b["nome"], delta)
    relacoes_npc.append({"de": a["nome"], "para": b["nome"], "delta": delta})

    if tipo == "fofoca":
        marca = {
            "autor": a["nome"],
            "tipo": "negativa",
            "titulo": "Assunto de bastidor",
            "detalhe": f"{a['nome']} comentou sobre o jogo de {protagonista} com {b['nome']}.",
        }
        ajustes.append({"nome": a["nome"], "delta_alianca": -2, "delta_romance": 0})
    elif tipo == "flerte":
        ajustes.append({"nome": b["nome"], "delta_alianca": 0, "delta_romance": 0})
    elif tipo == "alianca":
        ajustes.append({"nome": a["nome"], "delta_alianca": 3, "delta_romance": 0})
    elif tipo == "treta":
        marca = {
            "autor": a["nome"],
            "tipo": "negativa",
            "titulo": "Testa de ferro",
            "detalhe": f"{a['nome']} não escondeu a rivalidade na discussão com {b['nome']}.",
        }

    resumo = {
        "fofoca": f"Bastidor: {a['nome']} comentou sobre {protagonista} com {b['nome']}.",
        "flerte": f"Bastidor: {a['nome']} e {b['nome']} elevaram a tensão na {local}.",
        "treta": f"Bastidor: {a['nome']} e {b['nome']} discutiram na {local}.",
        "alianca": f"Bastidor: {a['nome']} e {b['nome']} fecharam aliança na {local}.",
        "traicao": f"Bastidor: {a['nome']} quebrou a palavra com {b['nome']}.",
        "jogo": f"Bastidor: {a['nome']}, {b['nome']} e {protagonista} discutiram o jogo.",
    }[tipo]

    return {
        "narracao": texto,
        "movimentos_elenco": [{"nome": b["nome"], "novo_local": local}],
        "ajustes_elenco": ajustes,
        "relacoes_npc": relacoes_npc,
        "nova_marca": marca,
        "resumo_memoria": resumo,
    }