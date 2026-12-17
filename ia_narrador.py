import json
import logging
import os
import random
import re
from google import genai
from google.genai import types

from elenco import criar_participante, distribuir_locais_iniciais, gerar_elenco_fallback
from motor_regras import COMODOS
from decisores_casa import evento_bastidor_autonomo
from contexto_mundo import ler_contexto

logger = logging.getLogger(__name__)

MODELO_PADRAO = "gemini-2.5-flash"


def _bloco_contexto_mundo() -> str:
    ctx = ler_contexto()
    if not ctx:
        return ""
    return (
        "\n\nCONTEXTO DO MUNDO REAL (pesquisado recentemente na internet):\n"
        f"{ctx}\n\n"
        "Use trends, gírias, músicas e referências de reality show deste contexto de forma NATURAL nas falas "
        "e cenas, como repertório dos participantes. Não force, não invente notícias fora deste contexto e "
        "não cite datas ou anos."
    )


def _resumo_estado_para_prompt(estado: dict) -> str:
    p = estado["personagem"]
    t = estado["temporada"]
    comodo_atual = t["comodo_atual"]

    no_mesmo_comodo = []
    fora_do_comodo = []
    nomes_vistos = set()
    emparedados = {e.lower() for e in (t.get("emparedados") or [])}

    for x in estado["elenco"]:
        if not x.get("ativo", True):
            continue
        nome_x = x["nome"]
        if nome_x in nomes_vistos:
            continue
        nomes_vistos.add(nome_x)

        mems_ind = x.get("memorias_individuais") or []
        mems_str = " | ".join(mems_ind[-5:]) if mems_ind else "Ainda construindo histórico com a protagonista."

        condicoes = []
        if nome_x == t.get("lider"):
            condicoes.append("LÍDER DA SEMANA (imune no Paredão, vive o conforto do VIP)")
        if nome_x == t.get("anjo"):
            condicoes.append("ANJO (escolheu um protegido imune)")
        if x.get("imune"):
            condicoes.append("IMUNE pela proteção do Anjo")
        if nome_x.lower() in emparedados:
            condicoes.append("EMPAREDADO(A) — sob pressão para ser eliminado(a)")
        if x.get("grupo") == "Xepa":
            condicoes.append("vive na Xepa (cama dura, comida simples, desgaste)")

        desc = (
            f"- {nome_x} ({x['idade']}a, {x['profissao']}): Aliança {x['alianca']}%, Romance {x['romance']}%, "
            f"Reputação {x.get('reputacao', 0):+d} | Grupo: {x.get('grupo', 'Xepa')} | "
            f"Traços de jogo: {', '.join(x.get('tracos') or ['Indefinido'])} | "
            f"Personalidade: {x['personalidade']} | "
            f"Condições: {'; '.join(condicoes) if condicoes else 'sem cargos nem proteções'} | "
            f"Tipo ideal: {x.get('tipo_ideal', '')} | Memórias individuais: [{mems_str}]"
        )
        if x.get("local") == comodo_atual:
            no_mesmo_comodo.append(desc)
        else:
            fora_do_comodo.append(desc)

    marcas = p.get("marcas", [])
    texto_marcas = (
        "\n".join(
            [f"- [{m['tipo'].upper()}] {m['titulo']} (por {m['autor']}): {m.get('detalhe', '')}" for m in marcas]
        )
        if marcas
        else "Nenhuma marca registrada ainda."
    )

    ultimas_cenas = []
    for item in estado.get("historico_cena", [])[-6:]:
        ultimas_cenas.append(f"[{item.get('tipo', 'cena')}] {item.get('texto', '')[:220]}")

    texto_paredao = ""
    if emparedados:
        nomes_emp = ", ".join(
            e for e in (t.get("emparedados") or [])
        )
        voto_jog = t.get("voto_jogadora")
        texto_paredao = (
            f"\nParedão da semana: {nomes_emp}"
            + (f" | A protagonista votou em: {voto_jog}" if voto_jog else " | A protagonista ainda não votou")
            + (f" | A protagonista está NO PAREDÃO" if p["nome"].lower() in emparedados else "")
        )

    memorias_gerais = estado["memoria_eventos"][-12:]
    return (
        f"Temporada: Semana {t['semana']}, Dia {t['dia']} | Etapa: {t['etapa_atual']} | Cenário Atual: {comodo_atual}\n"
        f"Líder: {t.get('lider') or 'Nenhum'} | Anjo: {t.get('anjo') or 'Nenhum'}{texto_paredao}\n"
        f"Protagonista: {p['nome']} ({p['idade']}a, {p['profissao']}, de {p['cidade']})\n"
        f"Estilo de Jogo: {p['estilo_jogo']} | Segredo oculto: {p.get('segredo', '')} | Grupo: {p['grupo']}\n"
        f"Atributos: {json.dumps(p['ficha'], ensure_ascii=False)}\n"
        f"Termômetro do Público (-100 a +100): {p['termometro_publico']}\n"
        f"Marcas deixadas na Protagonista:\n{texto_marcas}\n\n"
        f"PARTICIPANTES PRESENTES NESTA CENA (cada um aparece UMA ÚNICA VEZ — sem duplicidade):\n"
        + ("\n".join(no_mesmo_comodo) if no_mesmo_comodo else "Apenas a protagonista neste momento.")
        + "\n\nPARTICIPANTES FORA DESTA CENA NO MOMENTO (não devem entrar na conversa atual):\n"
        + ("\n".join(fora_do_comodo) if fora_do_comodo else "Todos estão envolvidos na cena.")
        + "\n\nÚltimos Acontecimentos:\n"
        + ("\n".join(ultimas_cenas) if ultimas_cenas else "Início da temporada.")
        + "\n\nLinha do Tempo Recente da Temporada:\n"
        + ("\n".join(memorias_gerais) if memorias_gerais else "Início da temporada — tudo está sendo construído do zero.")
    )


def _linhas_contexto_mundo(limite: int = 3) -> list[str]:
    ctx = ler_contexto()
    if not ctx:
        return []
    linhas = []
    for bruta in ctx.splitlines():
        limpa = bruta.strip().lstrip("-*•0123456789. ").strip()
        limpa = re.sub(
            r"^(BBB atual|trends?( nacional| viral)?|gí?rias? em alta|fofoca|notí?cias?|memes?|música(s)? em alta|assunto do momento)([^:]{0,30}:)?\s*",
            "",
            limpa,
            flags=re.IGNORECASE,
        ).strip()
        if len(limpa) >= 15:
            linhas.append(limpa[:90])
    random.shuffle(linhas)
    return linhas[:limite]


def _gerar_feed_offline_garantido(estado: dict, quantidade: int = 6) -> list[dict]:
    """Gera posts do Pulse 100% offline, na hora, sem repetir os textos da leva anterior."""
    p = estado["personagem"]
    t = estado["temporada"]
    nome_p = p.get("nome", "Você")
    term = int(p.get("termometro_publico", 0))
    comodo = t.get("comodo_atual", "Sala de Estar")
    etapa = t.get("etapa_atual", "Convivência")
    semana = t.get("semana", 1)
    dia = t.get("dia", 1)

    ativos = [x for x in estado.get("elenco", []) if x.get("ativo", True)]
    maior_rom = max(ativos, key=lambda x: x.get("romance", 0), default=None)
    maior_ali = max(ativos, key=lambda x: x.get("alianca", 0), default=None)
    alvo_aleatorio = random.choice(ativos) if ativos else None

    memorias = estado.get("memoria_eventos") or []
    ult_evento = memorias[-1] if memorias else ""

    marcas = p.get("marcas") or []
    ultima_marca = marcas[-1].get("titulo") if marcas else None

    anteriores_textos = {item.get("texto", "") for item in (estado.get("tweets_publico") or [])}

    if term >= 25:
        clima_p = f"{nome_p} tá com moral lá em cima ({term:+d}) — cada fala vira corte no feed."
    elif term <= -25:
        clima_p = f"{nome_p} tá no olho do furacão ({term:+d}) — metade defende, metade cobra."
    else:
        clima_p = f"Clima dividido com {nome_p} ({term:+d}), mas ninguém desgruda o olho da tela."

    perfis = [
        ("Lia do Recorte", "@liadorecorte", "Caçadora de microexpressões e cortes", "#PulseReality"),
        ("Radar de Aliança", "@radaralianca", "De olho em votos, grupos e estratégia", "#JogoAberto"),
        ("Ponto de Romance", "@pontoderomance", "Repara em olhares, clima e tensão", "#QuimicaNaCasa"),
        ("Voz do Sofá", "@vozdosofa", "Reação pura de quem assiste tudo", "#NaTelinha"),
        ("Balanço da Casa", "@balancodacasa", "Compara fala com atitude na prática", "#SemFiltro"),
        ("Plantão da Semana", "@plantaodasemana", "Acompanha cada etapa e virada", "#ViradaDeJogo"),
        ("Fogo Cruzado", "@fogocruzado_br", "Curte treta, resposta rápida e pressão", "#PressaoMaxima"),
        ("Observatório Pop", "@observatoriopop", "Lê a dinâmica geral do elenco", "#Bastidores"),
    ]
    random.shuffle(perfis)

    pool_frases = [
        clima_p,
        f"Passando na {comodo} agora: {nome_p} sabe exatamente onde pisa na Semana {semana}, Dia {dia}.",
        f"Em '{etapa}', {nome_p} tá medindo cada passo antes de mostrar as cartas.",
        (
            f"Aliança com {maior_ali['nome']} em {maior_ali['alianca']}% — será que segura até o fim?"
            if maior_ali
            else f"{nome_p} ainda não cravou aliança fechada com ninguém."
        ),
        (
            f"Romance com {maior_rom['nome']} chegou a {maior_rom['romance']}%... o subtexto entre os dois tá óbvio."
            if maior_rom and maior_rom.get("romance", 0) > 0
            else f"Ainda sem romance engatado, mas a tensão de {nome_p} promete render muito."
        ),
        (
            f"A marca '{ultima_marca}' colou em {nome_p} e vai pesar nas próximas decisões."
            if ultima_marca
            else f"Sem rótulo pesado em {nome_p} por enquanto — tudo em aberto."
        ),
        (
            f"{alvo_aleatorio['nome']} ({alvo_aleatorio['profissao']}) tem um jeito bem próprio que mexe com o jogo de {nome_p}."
            if alvo_aleatorio
            else "A dinâmica da casa tá mudando rápido."
        ),
        (
            f"Depois de '{ult_evento[:60]}', o jogo ficou ainda mais imprevisível."
            if ult_evento
            else f"Cada movimento na {comodo} muda o termômetro da casa."
        ),
        f"Quem piscou perdeu essa última cena de {nome_p} — a edição vai explorar isso em loop.",
        f"Tô achando {nome_p} bem consciente do que faz na {comodo}. Vamos ver até onde vai.",
    ]

    random.shuffle(pool_frases)

    frases_mundo = [
        f"O país inteiro comenta '{frase}' — e lá dentro da casa alguém nunca larga o celular."
        for frase in _linhas_contexto_mundo(3)
    ]
    if frases_mundo:
        pool_frases = frases_mundo + pool_frases

    posts = []

    for idx in range(min(quantidade, len(perfis))):
        autor, handle, bio, tag = perfis[idx]
        escolhida = None
        for frase in pool_frases:
            if frase not in anteriores_textos and all(frase != item["texto"] for item in posts):
                escolhida = frase
                break
        if not escolhida:
            escolhida = f"{pool_frases[idx % len(pool_frases)]} (Dia {dia})"

        posts.append(
            {
                "autor": autor,
                "handle": handle,
                "personalidade_comentarista": bio,
                "texto": escolhida,
                "tag": tag,
                "curtidas": f"{random.randint(1, 45)},{random.randint(100, 999)}",
                "reposts": f"{random.randint(80, 1600)}",
            }
        )

    return posts


def gerar_tweets_publico(
    estado: dict,
    quantidade: int = 6,
    usar_internet: bool = False,
    api_key: str | None = None,
) -> list[dict]:
    """Gera posts do Pulse 100% offline e de forma instantânea."""
    return _gerar_feed_offline_garantido(estado, quantidade=quantidade)


def gerar_elenco_por_ia(
    quantidade: int = 6,
    comodo_jogadora: str = "Sala de Estar",
    api_key: str | None = None,
) -> list[dict]:
    """Gera um elenco totalmente inédito com personalidades e segredos únicos para um novo save."""
    chave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not chave:
        return gerar_elenco_fallback(quantidade=quantidade, comodo_jogadora=comodo_jogadora)

    cliente = genai.Client(api_key=chave)
    prompt = (
        f"Crie {quantidade} participantes inéditos, marcantes e bem diferentes entre si para um reality show "
        f"brasileiro que mistura confinamento estratégico (estilo BBB) com romance intenso, sedução e drama. "
        f"Use nomes brasileiros variados e naturais, idades entre 20 e 32 anos, profissões reais, personalidades "
        f"complexas (com defeitos e qualidades), um segredo escondido e o tipo ideal de romance de cada um."
    )

    schema = types.Schema(
        type=types.Type.ARRAY,
        items=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "nome": types.Schema(type=types.Type.STRING),
                "idade": types.Schema(type=types.Type.INTEGER),
                "profissao": types.Schema(type=types.Type.STRING),
                "personalidade": types.Schema(type=types.Type.STRING),
                "segredo": types.Schema(type=types.Type.STRING),
                "tipo_ideal": types.Schema(type=types.Type.STRING),
            },
            required=["nome", "idade", "profissao", "personalidade", "segredo", "tipo_ideal"],
        ),
    )

    try:
        resp = cliente.models.generate_content(
            model=MODELO_PADRAO,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,
                temperature=1.0,
            ),
        )
        lista_raw = json.loads(resp.text)
        elenco = []
        nomes_usados = set()
        for idx, item in enumerate(lista_raw):
            nome_limpo = (item.get("nome") or "").strip()
            if not nome_limpo or nome_limpo.lower() in nomes_usados:
                continue
            nomes_usados.add(nome_limpo.lower())
            elenco.append(
                criar_participante(
                    nome=nome_limpo,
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
            if len(elenco) >= quantidade:
                break
        if len(elenco) >= 3:
            distribuir_locais_iniciais(elenco, comodo_jogadora=comodo_jogadora)
            return elenco
    except Exception:
        pass

    return gerar_elenco_fallback(quantidade=quantidade, comodo_jogadora=comodo_jogadora)


def gerar_introducao_entrada(estado: dict, api_key: str | None = None) -> str:
    """Gera a cena de abertura da entrada no programa sem duplicar personagens na cena."""
    p = estado["personagem"]
    t = estado["temporada"]
    comodo = t["comodo_atual"]

    vistos = set()
    presentes = []
    for x in estado["elenco"]:
        if x.get("ativo", True) and x.get("local") == comodo and x["nome"] not in vistos:
            vistos.add(x["nome"])
            presentes.append(x)

    nomes_presentes = ", ".join([f"{x['nome']} ({x['profissao']})" for x in presentes]) or "os primeiros participantes"

    chave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if chave:
        try:
            cliente = genai.Client(api_key=chave)
            instrucao = (
                "Você é um roteirista brasileiro de reality show de confinamento e romance, escrevendo em "
                "português brasileiro coloquial, no nível de um Wattpad popular e de um roleplay estilo "
                "Character.AI — texto com cara de gente real, nunca de IA. "
                "Diálogos com 'tá', 'pra', 'né', interrupções e gírias na medida; cada participante com a "
                "própria voz; narração em parágrafos curtos com muito diálogo; emoção mostrada por ação, "
                "não explicada. PROIBIDO: 'o ar ficou carregado', 'um silêncio pesou', 'uma mistura de "
                "emoções', 'por um instante', travessão em excesso. A cena é a primeira impressão do "
                "programa: pode ser sensorial (a câmera, o grito da casa, o calor), mas sem rebuscamento. "
                "REGRA DE UNICIDADE: cada personagem só pode aparecer UMA ÚNICA VEZ na cena, sem ações ou "
                "falas duplicadas ou contraditórias. Todos os relacionamentos começam do zero (0%)."
            )
            prompt = (
                "Escreva a cena de abertura apresentando a entrada da protagonista no programa e sua chegada "
                "ao cenário inicial, com os primeiros diálogos reais de quem está na cena.\n\n"
                + _resumo_estado_para_prompt(estado)
            )
            resp = cliente.models.generate_content(
                model=MODELO_PADRAO,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=instrucao,
                    temperature=0.92,
                ),
            )
            if resp and resp.text and resp.text.strip():
                return resp.text.strip()
        except Exception:
            pass

    primeiro = presentes[0]["nome"] if presentes else "um dos participantes"
    segundo = presentes[1]["nome"] if len(presentes) > 1 else None

    fala_extra = (
        f'\n\n— "Olha só quem acabou de chegar..." — comenta {segundo}, cruzando os braços com um meio sorriso '
        f'que mistura curiosidade e avaliação enquanto observa a chegada de {p["nome"]}.'
        if segundo
        else ""
    )

    return (
        f"As portas pesadas da casa se destravam com um estalo metálico, e {p['nome']} dá os primeiros passos "
        f"para dentro da {comodo}. O perfume do ambiente mistura madeira nova, café fresco e a tensão elétrica "
        f"de um confinamento que acabou de começar. De {p['cidade']}, com {p['idade']} anos e a bagagem de "
        f"{p['profissao']}, ela sabe que as primeiras impressões ali dentro valem ouro.\n\n"
        f"Na cena agora estão {nomes_presentes}. Ainda não há alianças fechadas nem romances definidos: "
        f"todos partem do absoluto zero, estudando cada gesto, cada tom de voz e cada silêncio.\n\n"
        f'— "Seja bem-vinda à casa, {p["nome"]}... achei que a porta já tinha fechado por hoje" — diz {primeiro}, '
        f"aproximando-se devagar com o olhar atento, sem entregar de graça o que realmente está pensando.{fala_extra}\n\n"
        f"As câmeras giram silenciosas no alto das paredes, capturando o instante exato em que {p['nome']} "
        f"decide como vai responder e qual impressão quer cravar logo no primeiro minuto."
    )


def _resposta_simulada_literaria(estado: dict, acao_jogadora: str, alvo_nome: str | None) -> dict:
    p = estado["personagem"]
    ficha = p["ficha"]
    comodo = estado["temporada"]["comodo_atual"]

    vistos = set()
    presentes = []
    for x in estado["elenco"]:
        if x.get("ativo", True) and x.get("local") == comodo and x["nome"] not in vistos:
            vistos.add(x["nome"])
            presentes.append(x)

    if not presentes:
        return {
            "narracao": (
                f"O silêncio da {comodo} parece amplificar cada passo de {p['nome']}. "
                f"Por alguns instantes ela fica só com os próprios pensamentos e o zumbido discreto das câmeras, "
                f"avaliando o próximo passo antes de puxar assunto com alguém."
            ),
            "ajustes_elenco": [],
            "movimentos_elenco": [],
            "nova_marca": None,
            "delta_termometro": 0,
            "resumo_memoria": f"{p['nome']} respirou fundo na {comodo} antes do próximo movimento.",
            "sugestoes": [
                "[Estratégia] Mudar de cenário para encontrar outros participantes",
                "[Drama] Ir até o Confessionário falar direto com o público",
                "[Carisma] Procurar alguém na Sala de Estar ou na Cozinha",
            ],
        }

    alvo_obj = next((x for x in presentes if alvo_nome and x["nome"].lower() == alvo_nome.lower()), None)
    if not alvo_obj:
        alvo_obj = random.choice(presentes)

    nome_alvo = alvo_obj["nome"]
    outros_presentes = [x["nome"] for x in presentes if x["nome"] != nome_alvo]
    cena_secundaria = (
        f"Pouco adiante na cena, {', '.join(outros_presentes)} trocam olhares rápidos, "
        f"fingindo naturalidade enquanto tentam pescar cada palavra da conversa."
        if outros_presentes
        else f"Apenas os dois no centro da cena deixam a conversa ainda mais carregada de intenção."
    )

    mems_alvo = alvo_obj.get("memorias_individuais") or []
    gancho_memoria = (
        f" levando em conta o que já aconteceu entre vocês ({mems_alvo[-1]})"
        if mems_alvo
        else ""
    )

    maior_atr = max(ficha, key=ficha.get)
    valor_atr = ficha[maior_atr]
    forca = random.randint(1, 10) + valor_atr

    if forca >= 12:
        fala_npc = (
            f'— "Você não perde tempo mesmo, né, {p["nome"]}?" — {nome_alvo} solta um sorriso de canto, '
            f"inclinando levemente o corpo para mais perto{gancho_memoria}, com os olhos entre a provocação e o interesse. "
            f'— "Gostei da franqueza. Aqui dentro todo mundo fica pisando em ovos, e você já chegou mudando o clima."'
        )
        d_alianca, d_romance, d_term = 5, 6, 3
        marca = {
            "autor": nome_alvo,
            "tipo": "positiva",
            "titulo": "Química e respeito imediato",
            "detalhe": f"{nome_alvo} sentiu firmeza e magnetismo na postura de {p['nome']}.",
        }
    elif forca >= 8:
        fala_npc = (
            f'— "Interessante você dizer isso logo agora..." — responde {nome_alvo}, apoiando uma mão na cintura '
            f"enquanto estuda a expressão de {p['nome']}{gancho_memoria} antes de continuar. "
            f'— "Vamos ver se o seu discurso se sustenta quando o jogo apertar de verdade."'
        )
        d_alianca, d_romance, d_term = 3, 2, 1
        marca = None
    else:
        fala_npc = (
            f'— "Olha, sem ofensa, mas isso soou ensaiado demais para mim" — {nome_alvo} ergue uma sobrancelha, '
            f"recuando meio passo com um olhar desconfiado{gancho_memoria}. "
            f'— "Se quiser ganhar minha confiança aqui dentro, vai precisar de bem mais do que frase de efeito."'
        )
        d_alianca, d_romance, d_term = -3, -1, -2
        marca = {
            "autor": nome_alvo,
            "tipo": "negativa",
            "titulo": "Pé atrás declarado",
            "detalhe": f"{nome_alvo} desconfiou das intenções de {p['nome']}.",
        }

    narracao = (
        f"{p['nome']} quebra o ritmo da cena e {acao_jogadora.strip().rstrip('.')}. O gesto muda "
        f"imediatamente a temperatura do momento, fazendo {nome_alvo} ({alvo_obj['profissao']}) interromper "
        f"o que fazia e voltar toda a atenção para ela.\n\n"
        f"{fala_npc}\n\n"
        f"{cena_secundaria}"
    )

    return {
        "narracao": narracao,
        "ajustes_elenco": [{"nome": nome_alvo, "delta_alianca": d_alianca, "delta_romance": d_romance}],
        "movimentos_elenco": [],
        "nova_marca": marca,
        "delta_termometro": d_term,
        "resumo_memoria": f"{p['nome']} interagiu com {nome_alvo}: {acao_jogadora[:85]}",
        "sugestoes": [
            f"[{maior_atr}] Sustentar o olhar com {nome_alvo} e responder com segurança",
            f"[Sedução] Diminuir a distância e falar mais baixo perto de {nome_alvo}",
            f"[Persuasão] Puxar {nome_alvo} para uma leitura estratégica do jogo",
        ],
    }


def gerar_turno_narrativo(
    estado: dict,
    acao_jogadora: str,
    alvo_nome: str | None = None,
    api_key: str | None = None,
) -> dict:
    """Gera turno literario usando memorias individuais e evitando duplicidade de personagens."""
    chave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not chave:
        return _resposta_simulada_literaria(estado, acao_jogadora, alvo_nome)

    cliente = genai.Client(api_key=chave)
    comodos_str = ", ".join(COMODOS)

    instrucao_sistema = (
        "Você é um roteirista brasileiro de reality show de confinamento e romance, escrevendo no nível de um "
        "Wattpad popular e de um roleplay estilo Character.AI. Seu texto TEM de parecer escrito por uma pessoa "
        "de verdade — nunca por uma IA.\n"
        "VOZ E ESTILO (regra mais importante):\n"
        "- Português brasileiro coloquial: 'tá', 'pra', 'né', 'cara', 'tipo', gírias na medida. Diálogos com "
        "interrupções, frases cortadas e retrucos, como conversa real.\n"
        "- Cada participante fala com a própria voz, definida pela personalidade: o Reservado responde pouco e "
        "observa; o Arrogante ordena; o Dramático se exagera; o Sedutor provoca com o olhar; o Fofoqueiro solta "
        "informação no pé do ouvido. Se dois personagens falarem igual, você errou.\n"
        "- Espelhe a protagonista: a ação dela no prompt é amostra do tom e do tamanho — se ela escreve curto, "
        "responda curto; se ela brincou, entre na brincadeira.\n"
        "- Narração em parágrafos curtos (1 a 3 frases) com MUITO diálogo. Mostre emoção por ação (morder o "
        "celular, cruzar os braços, desviar o olhar), nunca explique com rótulos ('ela sentiu que...').\n"
        "- PROIBIDO: 'o ar ficou carregado', 'um silêncio pesou', 'uma mistura de emoções', 'o coração acelerou', "
        "'por um instante', travessão em excesso, e terminar a cena com moralete ou resumo.\n"
        "- Seja enxuto: 2 a 4 parágrafos curtos no máximo, cortando num ponto vivo (uma pergunta no ar, um "
        "olhar trocado, uma porta batendo) — como cena real de episódio, nunca conclusão de conto.\n"
        "REGRAS DE MEMÓRIA E COERÊNCIA:\n"
        "1. Use as 'Memórias individuais' de cada participante para manter continuidade real — eles lembram "
        "de conversas, flertes, promessas, provocações e atritos anteriores.\n"
        "2. NUNCA coloque o mesmo personagem falando ou agindo duas vezes com reações contraditórias na mesma cena, "
        "e NUNCA coloque o mesmo personagem em dois lugares ao mesmo tempo.\n"
        "3. Considere as 'Marcas deixadas na Protagonista' nas reações dos personagens.\n"
        "4. Se uma interação marcar profundamente a protagonista (positiva ou negativamente), preencha 'nova_marca'.\n"
        f"5. Você pode movimentar 0 a 2 participantes para outros cenários válidos ({comodos_str}) em 'movimentos_elenco'.\n"
        "REGRAS DE PERSONALIDADE E JOGO (estilo BBB):\n"
        "6. Cada participante age SEGUNDO os 'Traços de jogo' e a 'Personalidade' informados: um Estrategista "
        "calcula e esconde intenções; um Competitivo quer vencer qualquer prova; um Leal defende os seus e pune "
        "traição; um Sedutor flerta e usa o charme; um Dramático eleva o tom e cria cena; um Ciumento desconfia "
        "e provoca; um Fofoqueiro espalha bastidores; um Reservado observa antes de falar; um Arrogante se acha "
        "o dono da casa. NUNCA faça um personagem agir contra esses traços sem um motivo forte dentro da cena.\n"
        "7. Respeite as condições de jogo: LÍDER é imune no Paredão e vive o conforto do VIP; ANJO guarda um "
        "protegido; EMPAREDADOS vivem sob pressão de eliminação; quem está na XEPa sofre desgaste (cama dura, "
        "comida simples) e reclama; quem está no VIP tem vantagem e pode soberba.\n"
        "8. Se participantes formarem ou romperem laços entre SILES (não com a protagonista), registre em "
        "'relacoes_npc' com delta entre -30 e +30 (negativo = rivalidade/traição, positivo = aproximação)."
    )

    prompt_usuario = (
        _resumo_estado_para_prompt(estado)
        + f"\nFoco / Alvo selecionado: {alvo_nome or 'Nenhum específico'}\n"
        + f"Ação da Protagonista: {acao_jogadora}\n\n"
        + _bloco_contexto_mundo()
        + "\nDesenvolva a cena com diálogos ricos e retorne os impactos."
    )

    schema_resposta = types.Schema(
        type=types.Type.OBJECT,
        properties={
            "narracao": types.Schema(type=types.Type.STRING),
            "ajustes_elenco": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "nome": types.Schema(type=types.Type.STRING),
                        "delta_alianca": types.Schema(type=types.Type.INTEGER),
                        "delta_romance": types.Schema(type=types.Type.INTEGER),
                    },
                    required=["nome", "delta_alianca", "delta_romance"],
                ),
            ),
            "movimentos_elenco": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "nome": types.Schema(type=types.Type.STRING),
                        "novo_local": types.Schema(type=types.Type.STRING),
                    },
                    required=["nome", "novo_local"],
                ),
            ),
            "relacoes_npc": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "de": types.Schema(type=types.Type.STRING),
                        "para": types.Schema(type=types.Type.STRING),
                        "delta": types.Schema(type=types.Type.INTEGER),
                    },
                    required=["de", "para", "delta"],
                ),
            ),
            "nova_marca": types.Schema(
                type=types.Type.OBJECT,
                nullable=True,
                properties={
                    "autor": types.Schema(type=types.Type.STRING),
                    "tipo": types.Schema(type=types.Type.STRING),
                    "titulo": types.Schema(type=types.Type.STRING),
                    "detalhe": types.Schema(type=types.Type.STRING),
                },
                required=["autor", "tipo", "titulo", "detalhe"],
            ),
            "delta_termometro": types.Schema(type=types.Type.INTEGER),
            "resumo_memoria": types.Schema(type=types.Type.STRING),
            "sugestoes": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(type=types.Type.STRING),
            ),
        },
        required=[
            "narracao",
            "ajustes_elenco",
            "movimentos_elenco",
            "delta_termometro",
            "resumo_memoria",
            "sugestoes",
        ],
    )

    try:
        resposta = cliente.models.generate_content(
            model=MODELO_PADRAO,
            contents=prompt_usuario,
            config=types.GenerateContentConfig(
                system_instruction=instrucao_sistema,
                response_mime_type="application/json",
                response_schema=schema_resposta,
                temperature=0.92,
            ),
        )
        dados = json.loads(resposta.text)
        dados["delta_termometro"] = max(-12, min(12, int(dados.get("delta_termometro", 0))))
        for item in dados.get("ajustes_elenco", []):
            item["delta_alianca"] = max(-10, min(10, int(item.get("delta_alianca", 0))))
            item["delta_romance"] = max(-10, min(10, int(item.get("delta_romance", 0))))
        return dados
    except Exception as erro:
        logger.warning("Falha na geração da IA narradora, usando fallback local: %s", erro)
        return _resposta_simulada_literaria(estado, acao_jogadora, alvo_nome)


def gerar_evento_autonomo_casa(estado: dict, api_key: str | None = None) -> dict:
    """Turno autonomo onde os participantes agem entre si conforme personalidade e traços de jogo."""
    ativos = [x for x in estado["elenco"] if x.get("ativo", True)]
    if len(ativos) < 2:
        return {
            "narracao": "A casa está silenciosa, com poucos participantes restantes observando os próximos passos.",
            "movimentos_elenco": [],
            "ajustes_elenco": [],
            "relacoes_npc": [],
            "nova_marca": None,
            "resumo_memoria": "Momento silencioso na casa.",
        }

    chave = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if chave:
        try:
            cliente = genai.Client(api_key=chave)
            instrucao = (
                "Você é um roteirista de reality show brasileiro (estilo BBB) escrevendo cenas de bastidor "
                "entre participantes, em português brasileiro coloquial, com diálogos reais entre aspas. "
                "Cada participante usa a PRÓPRIA VOZ, definida pelos 'Traços de jogo' (Reservado fala pouco, "
                "Arrogante ordena, Dramático se exagera, Sedutor provoca, Fofoqueiro espalha bastidores...). "
                "Narração enxuta: parágrafos curtos, muito diálogo, cena cortada num ponto vivo — sem moralete. "
                "PROIBIDO clichê de IA: 'o ar ficou carregado', 'um silêncio pesou', 'uma mistura de emoções', "
                "'por um instante', travessão em excesso.\n"
                "REGRAS DE PERSONALIDADE: cada participante age SEGUNDO os 'Traços de jogo' e a 'Personalidade' "
                "informados — Estrategista calcula e esconde intenções; Competitivo quer vencer; Leal defende os "
                "seus e pune traição; Sedutor flerta; Dramático eleva o tom; Ciumento desconfia; Fofoqueiro "
                "espalha bastidores; Reservado observa; Arrogante se acha o dono da casa. Escolha o tipo de "
                "acontecimento que MAIS COMBINA com os traços de quem está na cena (fofoca, flerte, treta, "
                "aliança, traição, jogo).\n"
                "REGRAS DE JOGO: respeite Líder (imune, VIP), Anjo (protegido), Emparedados (sob pressão), "
                "VIP (conforto) e Xepa (desgaste). Respeite as memórias individuais e nunca coloque o mesmo "
                "personagem em dois lugares. Se laços entre participantes mudarem (não com a protagonista), "
                "registre em 'relacoes_npc' com delta entre -30 e +30."
            )
            prompt = (
                "Gere um acontecimento autônomo de bastidor entre os outros participantes da casa enquanto "
                "a protagonista observa ou circula pelo programa. Mostre dois ou três participantes agindo "
                "conforme a personalidade de cada um, com diálogos reais.\n\n"
                + _resumo_estado_para_prompt(estado)
                + _bloco_contexto_mundo()
            )
            schema = types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "narracao": types.Schema(type=types.Type.STRING),
                    "movimentos_elenco": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(
                            type=types.Type.OBJECT,
                            properties={
                                "nome": types.Schema(type=types.Type.STRING),
                                "novo_local": types.Schema(type=types.Type.STRING),
                            },
                            required=["nome", "novo_local"],
                        ),
                    ),
                    "ajustes_elenco": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(
                            type=types.Type.OBJECT,
                            properties={
                                "nome": types.Schema(type=types.Type.STRING),
                                "delta_alianca": types.Schema(type=types.Type.INTEGER),
                                "delta_romance": types.Schema(type=types.Type.INTEGER),
                            },
                            required=["nome", "delta_alianca", "delta_romance"],
                        ),
                    ),
                    "relacoes_npc": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(
                            type=types.Type.OBJECT,
                            properties={
                                "de": types.Schema(type=types.Type.STRING),
                                "para": types.Schema(type=types.Type.STRING),
                                "delta": types.Schema(type=types.Type.INTEGER),
                            },
                            required=["de", "para", "delta"],
                        ),
                    ),
                    "nova_marca": types.Schema(
                        type=types.Type.OBJECT,
                        nullable=True,
                        properties={
                            "autor": types.Schema(type=types.Type.STRING),
                            "tipo": types.Schema(type=types.Type.STRING),
                            "titulo": types.Schema(type=types.Type.STRING),
                            "detalhe": types.Schema(type=types.Type.STRING),
                        },
                        required=["autor", "tipo", "titulo", "detalhe"],
                    ),
                    "resumo_memoria": types.Schema(type=types.Type.STRING),
                },
                required=["narracao", "movimentos_elenco", "ajustes_elenco", "relacoes_npc", "resumo_memoria"],
            )
            resp = cliente.models.generate_content(
                model=MODELO_PADRAO,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=instrucao,
                    response_mime_type="application/json",
                    response_schema=schema,
                    temperature=0.95,
                ),
            )
            return json.loads(resp.text)
        except Exception:
            pass

    return evento_bastidor_autonomo(estado)