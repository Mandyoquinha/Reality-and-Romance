import random
from motor_regras import COMODOS
from decisores_casa import extrair_tracos


POOL_PERSONAGENS_BASE = [
    {
        "nome": "Rafael",
        "idade": 25,
        "profissao": "Modelo e DJ",
        "personalidade": "Charmeiro, vaidoso, adora provocar olhares e evita confronto direto quando está por cima.",
        "segredo": "Já trocou mensagens com outro participante antes do confinamento.",
        "tipo_ideal": "Alguém confiante, com química imediata e que não faça joguinho barato.",
    },
    {
        "nome": "Bianca",
        "idade": 23,
        "profissao": "Advogada",
        "personalidade": "Observadora, afiada, estratégica e leal apenas a quem prova lealdade.",
        "segredo": "Descobriu uma mentira de um aliado mas guarda a carta para a formação de Paredão.",
        "tipo_ideal": "Alguém inteligente, firme e com boa leitura de jogo.",
    },
    {
        "nome": "Caio",
        "idade": 27,
        "profissao": "Personal Trainer",
        "personalidade": "Intenso, protetor, competitivo e com ciúmes fáceis.",
        "segredo": "Entrou endividado e enxerga cada voto como questão de sobrevivência.",
        "tipo_ideal": "Alguém carinhoso, presente e leal nas festas.",
    },
    {
        "nome": "Larissa",
        "idade": 22,
        "profissao": "Criadora de Conteúdo",
        "personalidade": "Espontânea, dramática na medida certa, adora festa e fofoca de bastidor.",
        "segredo": "Finge que não liga para o público, mas calcula cada expressão diante das câmeras.",
        "tipo_ideal": "Alguém divertido, espontâneo e que não tenha medo de aparecer.",
    },
    {
        "nome": "Henrique",
        "idade": 26,
        "profissao": "Arquiteto",
        "personalidade": "Calmo por fora, analítico, sedutor discreto e difícil de enganar.",
        "segredo": "Tem medo de se envolver emocionalmente e perder o foco estratégico.",
        "tipo_ideal": "Alguém misterioso, provocante e com conversa profunda.",
    },
    {
        "nome": "Isadora",
        "idade": 24,
        "profissao": "Maquiadora e Empreendedora",
        "personalidade": "Sincera até demais, expansiva, defende os seus e não leva desaforo.",
        "segredo": "Já viveu um romance conturbado com alguém famoso fora da casa.",
        "tipo_ideal": "Alguém transparente, carismático e sem meias palavras.",
    },
    {
        "nome": "Thiago",
        "idade": 28,
        "profissao": "Jornalista",
        "personalidade": "Articulado, irônico, ótimo em argumentos e imprevisível nas votações.",
        "segredo": "Anota mentalmente cada contradição que ouve na casa.",
        "tipo_ideal": "Alguém sagaz que goste de provocação intelectual.",
    },
    {
        "nome": "Marina",
        "idade": 21,
        "profissao": "Estudante de Artes",
        "personalidade": "Sensível, criativa, intensa nos afetos e imprevisível quando se sente rejeitada.",
        "segredo": "Esconde uma personalidade competitiva por trás do jeito doce.",
        "tipo_ideal": "Alguém acolhedor que traga intensidade sem frieza.",
    },
    {
        "nome": "Lucas",
        "idade": 26,
        "profissao": "Barman e Surfista",
        "personalidade": "Descontraído, sedutor nato, bom ouvinte e ótimo em ler climas de festa.",
        "segredo": "Sabe ouvir segredos de todo mundo sem entregar os próprios.",
        "tipo_ideal": "Alguém leve, magnético e cheio de atitude.",
    },
    {
        "nome": "Camila",
        "idade": 25,
        "profissao": "Atriz",
        "personalidade": "Magnética, teatral quando quer, sedutora e excelente em virar o jogo a seu favor.",
        "segredo": "Usa charme para testar quem é fácil de manipular.",
        "tipo_ideal": "Alguém que não se deixe intimidar pelo brilho dela.",
    },
    {
        "nome": "Gabriel",
        "idade": 24,
        "profissao": "Produtor Musical",
        "personalidade": "Reservado, intenso no olhar, leal a poucos e perigoso quando provocado.",
        "segredo": "Guarda rancor silencioso de quem o subestima.",
        "tipo_ideal": "Alguém autêntico, com química silenciosa e olhar marcante.",
    },
    {
        "nome": "Natália",
        "idade": 27,
        "profissao": "Nutricionista",
        "personalidade": "Firme, direta, estrategista fria na hora de votar e calorosa na convivência.",
        "segredo": "Está pronta para trair o próprio grupo se sentir que virou alvo.",
        "tipo_ideal": "Alguém maduro, leal e com presença forte.",
    },
]


def criar_participante(
    nome: str,
    idade: int,
    profissao: str,
    personalidade: str,
    segredo: str = "",
    tipo_ideal: str = "",
    alianca: int = 0,
    romance: int = 0,
    grupo: str = "Xepa",
    local: str = "Sala de Estar",
    id_participante: str | None = None,
) -> dict:
    """Cria um participante com localização única e relacionamentos zerados (0%)."""
    comodo_valido = local if local in COMODOS else "Sala de Estar"
    personal = personalidade.strip()
    return {
        "id": id_participante or f"p_{random.randint(1000, 9999)}",
        "nome": nome.strip(),
        "idade": int(idade),
        "profissao": profissao.strip(),
        "personalidade": personal,
        "tracos": extrair_tracos(personal),
        "segredo": segredo.strip(),
        "tipo_ideal": tipo_ideal.strip(),
        "alianca": max(0, min(100, int(alianca))),
        "romance": max(0, min(100, int(romance))),
        "grupo": grupo if grupo in ("VIP", "Xepa") else "Xepa",
        "local": comodo_valido,
        "ativo": True,
        "imune": False,
        "relacoes": {},
    }


def distribuir_locais_iniciais(elenco: list[dict], comodo_jogadora: str = "Sala de Estar") -> None:
    """Garante que cada participante esteja em UM único cômodo (parte com a jogadora, parte espalhada)."""
    outros_comodos = [c for c in COMODOS if c not in (comodo_jogadora, "Confessionário", "Festa")]
    for idx, p in enumerate(elenco):
        if idx < 3:
            p["local"] = comodo_jogadora
        else:
            p["local"] = random.choice(outros_comodos)


def gerar_elenco_fallback(quantidade: int = 6, comodo_jogadora: str = "Sala de Estar") -> list[dict]:
    """Sorteia participantes inéditos do pool base com 0% de Aliança e 0% de Romance."""
    escolhidos = random.sample(POOL_PERSONAGENS_BASE, k=min(quantidade, len(POOL_PERSONAGENS_BASE)))
    elenco = []
    for idx, item in enumerate(escolhidos):
        elenco.append(
            criar_participante(
                nome=item["nome"],
                idade=item["idade"],
                profissao=item["profissao"],
                personalidade=item["personalidade"],
                segredo=item["segredo"],
                tipo_ideal=item["tipo_ideal"],
                alianca=0,
                romance=0,
                grupo="Xepa",
                local=comodo_jogadora,
                id_participante=f"p_{idx + 1}",
            )
        )
    distribuir_locais_iniciais(elenco, comodo_jogadora=comodo_jogadora)
    return elenco


def movimentar_elenco_autonomo(elenco: list[dict], etapa_atual: str = "") -> list[str]:
    """Move alguns participantes entre cômodos sem nunca duplicar ninguém em dois locais."""
    ativos = [p for p in elenco if p.get("ativo", True)]
    if not ativos:
        return []

    if "Festa" in etapa_atual:
        for p in ativos:
            p["local"] = "Festa"
        return ["Toda a casa se reuniu na área da Festa."]

    comodos_livres = [c for c in COMODOS if c not in ("Confessionário", "Festa")]
    preferencia_grupo = {"VIP": "Quarto VIP", "Xepa": "Quarto Xepa"}
    movimentos = []
    qtd_mover = min(len(ativos), random.randint(1, 3))
    selecionados = random.sample(ativos, k=qtd_mover)
    for p in selecionados:
        opcoes = [c for c in comodos_livres if c != p.get("local")]
        if opcoes:
            preferido = preferencia_grupo.get(p.get("grupo", "Xepa"))
            if preferido in opcoes and random.random() < 0.4:
                novo_local = preferido
            else:
                novo_local = random.choice(opcoes)
            p["local"] = novo_local
            movimentos.append(f"{p['nome']} foi para {novo_local}.")
    return movimentos


def ajustar_relacao(
    elenco: list[dict],
    nome_participante: str,
    delta_alianca: int = 0,
    delta_romance: int = 0,
) -> dict | None:
    for p in elenco:
        if p["nome"].lower() == nome_participante.strip().lower():
            p["alianca"] = max(0, min(100, int(p["alianca"]) + int(delta_alianca)))
            p["romance"] = max(0, min(100, int(p["romance"]) + int(delta_romance)))
            return p
    return None


def listar_ativos(elenco: list[dict]) -> list[dict]:
    return [p for p in elenco if p.get("ativo", True)]


def listar_no_comodo(elenco: list[dict], comodo: str) -> list[dict]:
    return [p for p in elenco if p.get("ativo", True) and p.get("local") == comodo]