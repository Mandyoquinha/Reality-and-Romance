import json
import os
import random
import re
from flask import Flask, jsonify, render_template, request

from contexto_mundo import atualizar_em_background

from elenco import (
    ajustar_relacao,
    criar_participante,
    distribuir_locais_iniciais,
    listar_ativos,
    listar_no_comodo,
    movimentar_elenco_autonomo,
)
from ia_narrador import (
    gerar_elenco_por_ia,
    gerar_evento_autonomo_casa,
    gerar_introducao_entrada,
    gerar_tweets_publico,
    gerar_turno_narrativo,
)
from decisores_casa import (
    ajustar_relacao_npc,
    anjo_protege,
    escolher_vencedor,
    extrair_tracos,
    formar_paredao,
    peso_prova,
    peso_prova_jogadora,
    voto_da_casa,
)
from motor_regras import (
    ATRIBUTOS_PADRAO,
    COMODOS,
    ETAPAS_SEMANA,
    MAX_ATRIBUTO,
    MAX_INICIAL,
    MIN_INICIAL,
    PONTOS_INICIAIS,
    adicionar_pontos_evolucao,
    ajustar_termometro,
    classificar_termometro,
    criar_novo_estado,
    registrar_marca,
    rolar_teste_atributo,
    validar_ficha_inicial,
)

app = Flask(__name__)

# Sessões isoladas por jogador na memória e em subpastas saves/<player_id>/
SESSOES_JOGADORES: dict[str, dict | None] = {}
CHAVES_API_JOGADORES: dict[str, str] = {}
CHAVE_PADRAO_ENV: str = os.environ.get("GEMINI_API_KEY", "")
PASTA_SAVES_BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "saves")


def _limpar_id(texto: str, padrao: str = "convidado") -> str:
    limpo = re.sub(r"[^a-zA-Z0-9_-]", "", (texto or "").strip())
    return limpo[:48] if limpo else padrao


def _obter_player_id() -> str:
    header_id = request.headers.get("X-Player-Id", "")
    return _limpar_id(header_id, padrao="jogador_local")


def _obter_chave_api(player_id: str) -> str:
    header_key = (request.headers.get("X-Gemini-Key") or "").strip()
    if header_key:
        CHAVES_API_JOGADORES[player_id] = header_key
        return header_key
    return CHAVES_API_JOGADORES.get(player_id) or CHAVE_PADRAO_ENV


def _pasta_saves_jogador(player_id: str) -> str:
    caminho = os.path.join(PASTA_SAVES_BASE, player_id)
    os.makedirs(caminho, exist_ok=True)
    return caminho


def _arquivo_sessao_ativa(player_id: str) -> str:
    return os.path.join(_pasta_saves_jogador(player_id), "sessao_ativa.json")


def _guardar_save_isolado(player_id: str, estado: dict, save_id: str) -> str:
    pasta = _pasta_saves_jogador(player_id)
    sid = _limpar_id(save_id, padrao="save_1")
    estado["save_id"] = sid
    arquivo = os.path.join(pasta, f"{sid}.json")
    with open(arquivo, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)
    return arquivo


def _carregar_save_isolado(player_id: str, save_id: str) -> dict:
    pasta = _pasta_saves_jogador(player_id)
    sid = _limpar_id(save_id, padrao="save_1")
    arquivo = os.path.join(pasta, f"{sid}.json")
    if not os.path.exists(arquivo):
        raise FileNotFoundError(arquivo)
    with open(arquivo, "r", encoding="utf-8") as f:
        return json.load(f)


def _apagar_save_isolado(player_id: str, save_id: str) -> bool:
    pasta = _pasta_saves_jogador(player_id)
    sid = _limpar_id(save_id, padrao="save_1")
    arquivo = os.path.join(pasta, f"{sid}.json")
    if os.path.exists(arquivo):
        os.remove(arquivo)
        return True
    return False


def _listar_saves_isolados(player_id: str) -> list[dict]:
    pasta = _pasta_saves_jogador(player_id)
    lista = []
    for nome_arq in sorted(os.listdir(pasta)):
        if not nome_arq.endswith(".json") or nome_arq == "sessao_ativa.json":
            continue
        caminho = os.path.join(pasta, nome_arq)
        try:
            with open(caminho, "r", encoding="utf-8") as f:
                est = json.load(f)
            p = est.get("personagem") or {}
            t = est.get("temporada") or {}
            lista.append(
                {
                    "save_id": nome_arq[:-5],
                    "nome_personagem": p.get("nome", "Personagem"),
                    "idade": p.get("idade", 22),
                    "profissao": p.get("profissao", ""),
                    "semana": t.get("semana", 1),
                    "dia": t.get("dia", 1),
                    "etapa_atual": t.get("etapa_atual", ""),
                    "termometro": p.get("termometro_publico", 0),
                }
            )
        except Exception:
            continue
    return lista


def _marcar_sessao_ativa(player_id: str, save_id: str) -> None:
    with open(_arquivo_sessao_ativa(player_id), "w", encoding="utf-8") as f:
        json.dump({"save_id": save_id}, f)


def _limpar_sessao_ativa(player_id: str) -> None:
    try:
        os.remove(_arquivo_sessao_ativa(player_id))
    except FileNotFoundError:
        pass


def _restaurar_sessao_se_possivel(player_id: str) -> None:
    if SESSOES_JOGADORES.get(player_id) is not None:
        return
    try:
        with open(_arquivo_sessao_ativa(player_id), "r", encoding="utf-8") as f:
            dados = json.load(f)
        estado = _carregar_save_isolado(player_id, dados.get("save_id", ""))
        _garantir_reputacao_elenco(estado)
        _sincronizar_presenca_cena(estado)
        SESSOES_JOGADORES[player_id] = estado
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass


def _registrar_memoria_participante(estado: dict, nome_participante: str, texto: str) -> None:
    if not nome_participante or not texto:
        return
    for p in estado.get("elenco", []):
        if p.get("nome", "").lower() == nome_participante.strip().lower():
            mems = p.setdefault("memorias_individuais", [])
            limpo = texto.strip()
            if not mems or mems[-1] != limpo:
                mems.append(limpo)
            if len(mems) > 15:
                del mems[0]
            break


def _garantir_reputacao_elenco(estado: dict) -> None:
    for p in estado.get("elenco", []):
        if "memorias_individuais" not in p:
            p["memorias_individuais"] = []
        if "reputacao" not in p:
            p["reputacao"] = 0
        if not p.get("tracos"):
            p["tracos"] = extrair_tracos(p.get("personalidade", ""))
        if "relacoes" not in p or not isinstance(p.get("relacoes"), dict):
            p["relacoes"] = {}
        if "imune" not in p:
            p["imune"] = False
        val = max(-100, min(100, int(p.get("reputacao", 0))))
        p["reputacao"] = val
        if val >= 50:
            p["reputacao_rotulo"] = "Queridinho(a) da Casa"
        elif val >= 15:
            p["reputacao_rotulo"] = "Bem Visto(a)"
        elif val > -15:
            p["reputacao_rotulo"] = "Neutro(a) / Em Observação"
        elif val > -50:
            p["reputacao_rotulo"] = "Visado(a) / Polêmico(a)"
        else:
            p["reputacao_rotulo"] = "Queimado(a) no Jogo"

    t = estado.setdefault("temporada", {})
    t.setdefault("emparedados", [])
    t.setdefault("voto_jogadora", None)
    t.setdefault("lider", None)
    t.setdefault("anjo", None)
    per = estado.setdefault("personagem", {})
    per.setdefault("grupo", "Xepa")
    per.setdefault("imune", False)


def _sincronizar_presenca_cena(estado: dict, alvo_nome: str | None = None) -> list[str]:
    comodo_atual = estado["temporada"]["comodo_atual"]
    ativos = [p for p in estado.get("elenco", []) if p.get("ativo", True)]
    if not ativos:
        return []

    no_comodo = [p for p in ativos if p.get("local") == comodo_atual]
    if not no_comodo:
        qtd = min(2, len(ativos))
        escolhidos = random.sample(ativos, k=qtd)
        for p in escolhidos:
            p["local"] = comodo_atual
        no_comodo = escolhidos

    if alvo_nome:
        alvo_obj = next(
            (p for p in ativos if p.get("nome", "").lower() == alvo_nome.strip().lower()),
            None,
        )
        if alvo_obj and alvo_obj.get("local") != comodo_atual:
            alvo_obj["local"] = comodo_atual
            if alvo_obj not in no_comodo:
                no_comodo.append(alvo_obj)

    vistos = set()
    nomes_unicos = []
    for p in no_comodo:
        nome = p["nome"]
        if nome not in vistos:
            vistos.add(nome)
            nomes_unicos.append(nome)
    return nomes_unicos


def _pacote_estado(player_id: str) -> dict:
    saves = _listar_saves_isolados(player_id)
    estado = SESSOES_JOGADORES.get(player_id)
    tem_chave = bool(_obter_chave_api(player_id))

    if estado is None:
        return {
            "iniciado": False,
            "player_id": player_id,
            "saves": saves,
            "atributos_padrao": ATRIBUTOS_PADRAO,
            "pontos_iniciais": PONTOS_INICIAIS,
            "min_inicial": MIN_INICIAL,
            "max_inicial": MAX_INICIAL,
            "max_atributo": MAX_ATRIBUTO,
            "comodOS": COMODOS,
            "etapas_semana": ETAPAS_SEMANA,
            "tem_chave_api": tem_chave,
        }

    _garantir_reputacao_elenco(estado)
    term = estado["personagem"]["termometro_publico"]
    comodo_atual = estado["temporada"]["comodo_atual"]
    presentes = [p["nome"] for p in listar_no_comodo(estado["elenco"], comodo_atual)]

    return {
        "iniciado": True,
        "player_id": player_id,
        "saves": saves,
        "estado": estado,
        "presentes_comodo": presentes,
        "classificacao_termometro": classificar_termometro(term),
        "atributos_padrao": ATRIBUTOS_PADRAO,
        "max_atributo": MAX_ATRIBUTO,
        "comodOS": COMODOS,
        "etapas_semana": ETAPAS_SEMANA,
        "tem_chave_api": tem_chave,
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/estado")
def api_estado():
    pid = _obter_player_id()
    _restaurar_sessao_se_possivel(pid)
    atualizar_em_background(_obter_chave_api(pid))
    return jsonify(_pacote_estado(pid))


@app.route("/api/restaurar-estado", methods=["POST"])
def api_restaurar_estado():
    pid = _obter_player_id()
    dados = request.get_json(force=True) or {}
    estado = dados.get("estado")
    valido = (
        isinstance(estado, dict)
        and isinstance(estado.get("personagem"), dict)
        and isinstance(estado.get("elenco"), list)
        and isinstance(estado.get("temporada"), dict)
    )
    if not valido:
        return jsonify({"ok": False, "erro": "Estado inválido"}), 400
    SESSOES_JOGADORES[pid] = estado
    _garantir_reputacao_elenco(estado)
    _sincronizar_presenca_cena(estado)
    _guardar_save_isolado(pid, estado, estado.get("save_id") or "restaurado")
    _marcar_sessao_ativa(pid, estado["save_id"])
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


@app.route("/api/configurar-api", methods=["POST"])
def api_configurar_api():
    pid = _obter_player_id()
    dados = request.get_json(force=True) or {}
    chave = (dados.get("api_key") or "").strip()
    if chave:
        CHAVES_API_JOGADORES[pid] = chave
    else:
        CHAVES_API_JOGADORES.pop(pid, None)
    return jsonify({"ok": True, "tem_chave_api": bool(_obter_chave_api(pid))})


@app.route("/api/pulse", methods=["POST"])
def api_pulse():
    pid = _obter_player_id()
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400

    dados = request.get_json(force=True) or {}
    qtd = max(4, min(10, int(dados.get("quantidade") or 6)))
    posts = gerar_tweets_publico(estado, quantidade=qtd)
    estado["tweets_publico"] = posts
    _guardar_save_isolado(pid, estado, estado["save_id"])
    atualizar_em_background(_obter_chave_api(pid))
    return jsonify({"ok": True, "posts": posts, "pacote": _pacote_estado(pid)})


@app.route("/api/gerar-elenco", methods=["POST"])
def api_gerar_elenco():
    pid = _obter_player_id()
    chave = _obter_chave_api(pid)
    dados = request.get_json(force=True) or {}
    qtd = max(4, min(10, int(dados.get("quantidade") or 6)))
    elenco = gerar_elenco_por_ia(
        quantidade=qtd,
        comodo_jogadora="Sala de Estar",
        api_key=chave,
    )
    for p in elenco:
        p["reputacao"] = 0
        p["memorias_individuais"] = []
    return jsonify({"ok": True, "elenco": elenco})


@app.route("/api/editar-participante", methods=["POST"])
def api_editar_participante():
    pid = _obter_player_id()
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400

    dados = request.get_json(force=True) or {}
    part_id = dados.get("id")
    nome = (dados.get("nome") or "").strip()

    alvo = None
    for p in estado.get("elenco", []):
        if (part_id and p.get("id") == part_id) or (nome and p.get("nome", "").lower() == nome.lower()):
            alvo = p
            break

    if not alvo:
        return jsonify({"ok": False, "erro": "Participante não encontrado."}), 404

    if "nome" in dados and (dados["nome"] or "").strip():
        alvo["nome"] = dados["nome"].strip()
    if "idade" in dados:
        alvo["idade"] = max(18, min(80, int(dados["idade"] or alvo.get("idade", 24))))
    if "profissao" in dados:
        alvo["profissao"] = (dados["profissao"] or "").strip()
    if "personalidade" in dados:
        alvo["personalidade"] = (dados["personalidade"] or "").strip()
        alvo["tracos"] = extrair_tracos(alvo["personalidade"])
    if "segredo" in dados:
        alvo["segredo"] = (dados["segredo"] or "").strip()
    if "tipo_ideal" in dados:
        alvo["tipo_ideal"] = (dados["tipo_ideal"] or "").strip()

    estado["memoria_eventos"].append(
        f"Perfil de {alvo['nome']} atualizado: {alvo['personalidade'][:80]}"
    )
    _guardar_save_isolado(pid, estado, estado["save_id"])
    return jsonify({"ok": True, "participante": alvo, "pacote": _pacote_estado(pid)})


@app.route("/api/iniciar-temporada", methods=["POST"])
def api_iniciar_temporada():
    pid = _obter_player_id()
    chave = _obter_chave_api(pid)
    dados = request.get_json(force=True) or {}

    personagem = dados.get("personagem") or {}
    ficha_raw = personagem.get("ficha") or {}
    ficha = {k: int(ficha_raw.get(k, MIN_INICIAL)) for k in ATRIBUTOS_PADRAO}

    personagem_formatado = {
        "nome": personagem.get("nome") or "Jogadora",
        "idade": int(personagem.get("idade") or 22),
        "profissao": personagem.get("profissao") or "Influencer",
        "cidade": personagem.get("cidade") or "São Paulo",
        "segredo": personagem.get("segredo") or "Entrou com um objetivo secreto na casa.",
        "estilo_jogo": personagem.get("estilo_jogo") or "Estrategista com toque de romance",
        "ficha": ficha,
    }

    elenco_recebido = dados.get("elenco") or []
    elenco = []
    for idx, p in enumerate(elenco_recebido):
        part = criar_participante(
            nome=p.get("nome") or f"Participante {idx + 1}",
            idade=int(p.get("idade") or 24),
            profissao=p.get("profissao") or "Criador(a)",
            personalidade=p.get("personalidade") or "Intenso(a) e imprevisível.",
            segredo=p.get("segredo") or "",
            tipo_ideal=p.get("tipo_ideal") or "",
            alianca=0,
            romance=0,
            grupo=p.get("grupo", "Xepa"),
            local=p.get("local") or "Sala de Estar",
            id_participante=p.get("id") or f"p_{idx + 1}",
        )
        part["reputacao"] = int(p.get("reputacao", 0))
        part["memorias_individuais"] = []
        elenco.append(part)

    if not elenco:
        elenco = gerar_elenco_por_ia(
            quantidade=6,
            comodo_jogadora="Sala de Estar",
            api_key=chave,
        )
    else:
        distribuir_locais_iniciais(elenco, comodo_jogadora="Sala de Estar")

    try:
        ficha_valida, msg_ficha = validar_ficha_inicial(ficha)
        if not ficha_valida:
            return jsonify({"ok": False, "erro": msg_ficha}), 400

        save_id = dados.get("save_id") or f"save_{random.randint(10000, 99999)}"
        estado = criar_novo_estado(personagem_formatado, elenco, save_id=save_id)
        _garantir_reputacao_elenco(estado)
        presentes_iniciais = _sincronizar_presenca_cena(estado)
        for nome_p in presentes_iniciais:
            _registrar_memoria_participante(
                estado,
                nome_p,
                f"Conheceu {estado['personagem']['nome']} na chegada à casa.",
            )
        abertura = gerar_introducao_entrada(estado, api_key=chave)
        estado["historico_cena"].append(
            {"tipo": "narracao", "texto": abertura, "detalhe": "Entrada na Casa • Semana 1"}
        )
        estado["tweets_publico"] = gerar_tweets_publico(estado, quantidade=6)
        SESSOES_JOGADORES[pid] = estado
        _guardar_save_isolado(pid, estado, estado["save_id"])
        _marcar_sessao_ativa(pid, estado["save_id"])
        return jsonify({"ok": True, "pacote": _pacote_estado(pid)})
    except ValueError as erro:
        return jsonify({"ok": False, "erro": str(erro)}), 400


@app.route("/api/acao", methods=["POST"])
def api_acao():
    pid = _obter_player_id()
    chave = _obter_chave_api(pid)
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400

    dados = request.get_json(force=True) or {}
    acao = (dados.get("acao") or "").strip()
    alvo = (dados.get("alvo") or "").strip() or None
    atributo_teste = dados.get("atributo_teste")

    if not acao:
        return jsonify({"ok": False, "erro": "Digite ou escolha uma ação."}), 400

    presentes_cena = _sincronizar_presenca_cena(estado, alvo_nome=alvo)

    detalhe_teste = None
    bonus_termometro = 0
    if atributo_teste and atributo_teste in estado["personagem"]["ficha"]:
        valor_atr = estado["personagem"]["ficha"][atributo_teste]
        teste = rolar_teste_atributo(valor_atr, dificuldade=11)
        detalhe_teste = (
            f"Teste de {atributo_teste}: d10({teste['dado']}) + {teste['atributo']} "
            f"= {teste['total']} vs dif. {teste['dificuldade']} -> "
            f"{'SUCESSO' if teste['sucesso'] else 'FALHA/TENSÃO'}"
        )
        bonus_termometro = 2 if teste["sucesso"] else -2

    resultado_ia = gerar_turno_narrativo(
        estado,
        acao_jogadora=acao,
        alvo_nome=alvo,
        api_key=chave,
    )

    for ajuste in resultado_ia.get("ajustes_elenco", []):
        nome_aj = (ajuste.get("nome") or "").strip()
        d_ali = int(ajuste.get("delta_alianca", 0))
        d_rom = int(ajuste.get("delta_romance", 0))
        part_atualizado = ajustar_relacao(
            estado["elenco"],
            nome_participante=nome_aj,
            delta_alianca=d_ali,
            delta_romance=d_rom,
        )
        if part_atualizado:
            delta_rep = max(-10, min(10, (d_ali + d_rom) // 2))
            part_atualizado["reputacao"] = max(
                -100, min(100, int(part_atualizado.get("reputacao", 0)) + delta_rep)
            )
            _registrar_memoria_participante(
                estado,
                part_atualizado["nome"],
                f"Interagiu com {estado['personagem']['nome']} ({acao[:75]}) | Aliança {d_ali:+d}%, Romance {d_rom:+d}%.",
            )

    if alvo and alvo in presentes_cena:
        _registrar_memoria_participante(
            estado,
            alvo,
            f"{estado['personagem']['nome']} dirigiu-se a {alvo}: {acao[:75]}.",
        )

    comodos_ocupados_por_nome = {}
    for mov in resultado_ia.get("movimentos_elenco", []):
        nome_m = (mov.get("nome") or "").strip()
        novo_local = mov.get("novo_local")
        if nome_m and novo_local in COMODOS and novo_local != "Confessionário":
            if nome_m.lower() not in comodos_ocupados_por_nome:
                comodos_ocupados_por_nome[nome_m.lower()] = novo_local
                for part in estado["elenco"]:
                    if part["nome"].lower() == nome_m.lower() and part.get("ativo", True):
                        part["local"] = novo_local

    for rel in resultado_ia.get("relacoes_npc", []) or []:
        ajustar_relacao_npc(
            estado["elenco"],
            rel.get("de", ""),
            rel.get("para", ""),
            int(rel.get("delta", 0) or 0),
        )

    marca = resultado_ia.get("nova_marca")
    if isinstance(marca, dict) and marca.get("autor") and marca.get("titulo"):
        registrar_marca(
            estado,
            autor=marca["autor"],
            tipo=marca.get("tipo", "positiva"),
            titulo=marca["titulo"],
            detalhe=marca.get("detalhe", ""),
        )
        _registrar_memoria_participante(
            estado,
            marca["autor"],
            f"Marcou {estado['personagem']['nome']} como '{marca['titulo']}'.",
        )

    delta_term = int(resultado_ia.get("delta_termometro", 0)) + bonus_termometro
    resumo_mem = resultado_ia.get("resumo_memoria", acao[:80])
    ajustar_termometro(
        estado,
        delta=delta_term,
        motivo=resumo_mem,
    )

    estado["historico_cena"].append(
        {
            "tipo": "jogadora",
            "texto": f"{estado['personagem']['nome']}: {acao}",
            "detalhe": detalhe_teste,
        }
    )
    estado["historico_cena"].append(
        {
            "tipo": "narracao",
            "texto": resultado_ia.get("narracao", ""),
            "detalhe": f"Termômetro: {delta_term:+d}",
        }
    )

    _garantir_reputacao_elenco(estado)
    _guardar_save_isolado(pid, estado, estado["save_id"])
    return jsonify(
        {
            "ok": True,
            "sugestoes": resultado_ia.get("sugestoes", []),
            "pacote": _pacote_estado(pid),
        }
    )


@app.route("/api/turno-autonomo", methods=["POST"])
def api_turno_autonomo():
    pid = _obter_player_id()
    chave = _obter_chave_api(pid)
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400

    evento = gerar_evento_autonomo_casa(estado, api_key=chave)

    movidos = set()
    for mov in evento.get("movimentos_elenco", []):
        nome_m = (mov.get("nome") or "").strip().lower()
        novo_local = mov.get("novo_local")
        if nome_m and nome_m not in movidos and novo_local in COMODOS and novo_local != "Confessionário":
            movidos.add(nome_m)
            for part in estado["elenco"]:
                if part["nome"].lower() == nome_m and part.get("ativo", True):
                    part["local"] = novo_local

    for rel in evento.get("relacoes_npc", []) or []:
        ajustar_relacao_npc(
            estado["elenco"],
            rel.get("de", ""),
            rel.get("para", ""),
            int(rel.get("delta", 0) or 0),
        )

    for ajuste in evento.get("ajustes_elenco", []):
        d_ali = int(ajuste.get("delta_alianca", 0))
        d_rom = int(ajuste.get("delta_romance", 0))
        part_atualizado = ajustar_relacao(
            estado["elenco"],
            nome_participante=ajuste.get("nome", ""),
            delta_alianca=d_ali,
            delta_romance=d_rom,
        )
        if part_atualizado:
            part_atualizado["reputacao"] = max(
                -100, min(100, int(part_atualizado.get("reputacao", 0)) + random.choice([-3, 2, 4]))
            )
            _registrar_memoria_participante(
                estado,
                part_atualizado["nome"],
                f"Bastidor na casa envolvendo {estado['personagem']['nome']}: {evento.get('resumo_memoria', '')[:75]}",
            )

    marca = evento.get("nova_marca")
    if isinstance(marca, dict) and marca.get("autor") and marca.get("titulo"):
        registrar_marca(
            estado,
            autor=marca["autor"],
            tipo=marca.get("tipo", "positiva"),
            titulo=marca["titulo"],
            detalhe=marca.get("detalhe", ""),
        )

    if evento.get("resumo_memoria"):
        estado["memoria_eventos"].append(evento["resumo_memoria"])

    estado["historico_cena"].append(
        {
            "tipo": "narracao",
            "texto": evento.get("narracao", ""),
            "detalhe": "Movimento Autônomo da Casa",
        }
    )

    _garantir_reputacao_elenco(estado)
    _guardar_save_isolado(pid, estado, estado["save_id"])
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


@app.route("/api/votar-eliminacao", methods=["POST"])
def api_votar_eliminacao():
    pid = _obter_player_id()
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400

    dados = request.get_json(force=True) or {}
    alvo = (dados.get("alvo") or "").strip()
    t = estado["temporada"]
    emparedados = list(t.get("emparedados") or [])

    if not emparedados:
        return jsonify({"ok": False, "erro": "Não há Paredão ativo para votar."}), 400
    if any(e.strip().lower() == estado["personagem"]["nome"].strip().lower() for e in emparedados):
        return jsonify({"ok": False, "erro": "Você está no Paredão e não vota."}), 400
    if not any(e.strip().lower() == alvo.lower() for e in emparedados):
        return jsonify({"ok": False, "erro": "Escolha alguém que está no Paredão."}), 400

    t["voto_jogadora"] = alvo
    estado["memoria_eventos"].append(f"{estado['personagem']['nome']} votou para eliminar {alvo} no Paredão.")
    estado["historico_cena"].append(
        {
            "tipo": "sistema",
            "texto": f"🗳 Seu voto no Paredão: {alvo}. A casa decide na Eliminação...",
            "detalhe": None,
        }
    )
    _guardar_save_isolado(pid, estado, estado["save_id"])
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


@app.route("/api/confessionario", methods=["POST"])
def api_confessionario():
    pid = _obter_player_id()
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400

    dados = request.get_json(force=True) or {}
    fala = (dados.get("fala") or "").strip()
    if not fala:
        return jsonify({"ok": False, "erro": "Escreva sua fala para o Confessionário."}), 400

    delta = random.choice([-4, 2, 4, 6])
    novo_valor = ajustar_termometro(
        estado,
        delta=delta,
        motivo=f"Confessionário: \"{fala[:70]}\"",
    )
    texto = (
        f"No Confessionário, longe dos olhos dos demais participantes, {estado['personagem']['nome']} "
        f"olha direto para a câmera e desabafa: \"{fala}\"\n\n"
        f"Do lado de fora, a edição recorta o momento e a audiência reage imediatamente "
        f"(Termômetro {delta:+d}, agora em {novo_valor})."
    )
    estado["historico_cena"].append(
        {"tipo": "confessionario", "texto": texto, "detalhe": f"Público {delta:+d}"}
    )
    _guardar_save_isolado(pid, estado, estado["save_id"])
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


@app.route("/api/mudar-comodo", methods=["POST"])
def api_mudar_comodo():
    pid = _obter_player_id()
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400
    dados = request.get_json(force=True) or {}
    comodo = dados.get("comodo")
    if comodo in COMODOS:
        estado["temporada"]["comodo_atual"] = comodo
        presentes = _sincronizar_presenca_cena(estado)
        quem_ta = (
            f"Estão por perto na cena: {', '.join(presentes)}."
            if presentes
            else "A cena está tranquila no momento."
        )
        estado["historico_cena"].append(
            {
                "tipo": "sistema",
                "texto": f"{estado['personagem']['nome']} seguiu para {comodo}. {quem_ta}",
                "detalhe": None,
            }
        )
        _guardar_save_isolado(pid, estado, estado["save_id"])
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


@app.route("/api/avancar-etapa", methods=["POST"])
def api_avancar_etapa():
    pid = _obter_player_id()
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400

    t = estado["temporada"]
    ativos = listar_ativos(estado["elenco"])
    etapa_encerrada = t["etapa_atual"]
    nome_jogadora = estado["personagem"]["nome"]
    mensagem_dinamica = ""

    if etapa_encerrada == "Prova do Líder & VIP/Xepa" and ativos:
        pesos = {p["nome"]: peso_prova(p) for p in ativos}
        pesos[nome_jogadora] = peso_prova_jogadora(
            estado["personagem"]["ficha"], estado["personagem"].get("grupo", "Xepa")
        )
        vencedor = escolher_vencedor(pesos)
        t["lider"] = vencedor
        if vencedor.strip().lower() == nome_jogadora.strip().lower():
            estado["personagem"]["grupo"] = "VIP"
            estado["personagem"]["pontos_evolucao"] += 1
            ajustar_termometro(estado, delta=3, motivo="Você venceu a Prova do Líder e garantiu o Quarto VIP.")
            mensagem_dinamica = "👑 Você venceu a Prova do Líder! Quarto VIP garantido e imunidade no Paredão (+1 Ponto de Evolução)."
        else:
            for p in estado["elenco"]:
                if p["nome"] == vencedor:
                    p["reputacao"] = max(-100, min(100, int(p.get("reputacao", 0)) + 8))
                    _registrar_memoria_participante(
                        estado, vencedor, f"Venceu a Prova do Líder e garantiu o Quarto VIP (Semana {t['semana']})."
                    )
            mensagem_dinamica = f"👑 {vencedor} venceu a Prova do Líder e garantiu o Quarto VIP — imunidade no Paredão!"
        for p in estado["elenco"]:
            if p.get("ativo", True):
                p["grupo"] = "VIP" if p["nome"] == vencedor else "Xepa"
    elif etapa_encerrada == "Convivência & Prova do Anjo" and ativos:
        pesos_anjo = {p["nome"]: peso_prova(p) for p in ativos if p["nome"] != t.get("lider")}
        if pesos_anjo:
            anjo = escolher_vencedor(pesos_anjo)
            t["anjo"] = anjo
            for p in estado["elenco"]:
                if p["nome"] == anjo:
                    p["grupo"] = "VIP"
                    p["reputacao"] = max(-100, min(100, int(p.get("reputacao", 0)) + 5))
                    _registrar_memoria_participante(
                        estado, anjo, f"Venceu a Prova do Anjo e virou o(a) Anjo(a) da Semana {t['semana']}."
                    )
            protegido = anjo_protege(estado)
            if protegido and protegido.strip().lower() == nome_jogadora.strip().lower():
                estado["personagem"]["imune"] = True
                ajustar_termometro(estado, delta=2, motivo="O Anjo da semana te escolheu como protegido(a).")
                mensagem_dinamica = f"😇 {anjo} venceu a Prova do Anjo — e escolheu VOCÊ como protegido(a)! Imunidade no Paredão."
            elif protegido:
                for p in estado["elenco"]:
                    if p["nome"] == protegido:
                        p["imune"] = True
                        _registrar_memoria_participante(
                            estado, anjo, f"Protegeu {protegido} com a imunidade do Anjo (Semana {t['semana']})."
                        )
                mensagem_dinamica = f"😇 {anjo} venceu a Prova do Anjo e protegeu {protegido} com imunidade no Paredão."
            else:
                mensagem_dinamica = f"😇 {anjo} venceu a Prova do Anjo, mas guardou segredo sobre o protegido..."
        else:
            mensagem_dinamica = "Pouca gente na casa — a Prova do Anjo foi suspensa."
    elif etapa_encerrada == "Confessionário & Paredão":
        emparedados = formar_paredao(estado)
        t["emparedados"] = emparedados
        t["voto_jogadora"] = None
        if emparedados:
            jog_no_paredao = any(e.strip().lower() == nome_jogadora.strip().lower() for e in emparedados)
            mensagem_dinamica = f"🔥 Paredão da Semana {t['semana']}: {', '.join(emparedados)}." + (
                " Você está no Paredão — a casa decide se você continua!" if jog_no_paredao else ""
            )
            for e in emparedados:
                _registrar_memoria_participante(
                    estado, e, f"Enfrentou o Paredão da Semana {t['semana']} sob pressão máxima."
                )
    elif etapa_encerrada == "Jogo da Discórdia & Eliminação":
        resultado = voto_da_casa(estado)
        eliminado = resultado["eliminado"]
        if eliminado and len(ativos) > 2:
            for p in estado["elenco"]:
                if p["nome"] == eliminado:
                    p["ativo"] = False
                    p["imune"] = False
            t["eliminados"].append(eliminado)
            votos_txt = ", ".join(f"{e} ({resultado['votos'].get(e, 0)})" for e in (t.get("emparedados") or []))
            if resultado["jogadora_no_paredao"]:
                ajustar_termometro(estado, delta=4, motivo="Sobreviveu ao Paredão sob pressão máxima da casa.")
                mensagem_dinamica = f"🗳 Votação — {votos_txt}. {eliminado} deixou a casa, e você sobreviveu ao Paredão! (+4 no termômetro)"
            else:
                ajustar_termometro(estado, delta=2, motivo="Sobreviveu a mais uma rodada.")
                mensagem_dinamica = f"🗳 Votação — {votos_txt}. {eliminado} deixa a casa!"
            _registrar_memoria_participante(
                estado,
                eliminado,
                f"Eliminado(a) no Paredão da Semana {t['semana']} com {resultado['votos'].get(eliminado, 0)} voto(s).",
            )
            estado["memoria_eventos"].append(
                f"Paredão da Semana {t['semana']} — " + "; ".join(resultado["detalhe"][-6:]) + f" | Eliminado(a): {eliminado}."
            )
        else:
            mensagem_dinamica = "A noite foi de Discórdia, mas sem eliminação desta vez."
        t["emparedados"] = []
        t["voto_jogadora"] = None
        for p in estado["elenco"]:
            p["imune"] = False
        estado["personagem"]["imune"] = False

    if t.get("lider") and etapa_encerrada not in ("Prova do Líder & VIP/Xepa",):
        vips = []
        xepas = []
        for p in ativos:
            if p.get("grupo") == "VIP":
                p["reputacao"] = max(-100, min(100, int(p.get("reputacao", 0)) + random.randint(1, 2)))
                vips.append(p["nome"])
            else:
                p["reputacao"] = max(-100, min(100, int(p.get("reputacao", 0)) - random.randint(1, 2)))
                xepas.append(p["nome"])
                if random.random() < 0.2:
                    _registrar_memoria_participante(
                        estado, p["nome"], f"Desgaste da Xepa na Semana {t['semana']}: cama dura e comida simples cobrando preço."
                    )
        if estado["personagem"].get("grupo") == "VIP":
            ajustar_termometro(estado, delta=1, motivo="O conforto do VIP caiu bem com o público.")
        else:
            ajustar_termometro(estado, delta=-1, motivo="A rotina pesada da Xepa mexeu com a imagem da protagonista.")

    t["indice_etapa"] += 1
    t["dia"] += 1
    if t["indice_etapa"] >= len(ETAPAS_SEMANA):
        t["indice_etapa"] = 0
        t["semana"] += 1
        t["lider"] = None
        t["anjo"] = None
        t["emparedados"] = []
        t["voto_jogadora"] = None
        for p in estado["elenco"]:
            p["grupo"] = "Xepa"
            p["imune"] = False
        estado["personagem"]["grupo"] = "Xepa"
        estado["personagem"]["imune"] = False
        estado["personagem"]["pontos_evolucao"] += 1
        mensagem_dinamica += " Nova semana iniciada (+1 Ponto de Evolução disponível na sua ficha)!"

    t["etapa_atual"] = ETAPAS_SEMANA[t["indice_etapa"]]
    movimentar_elenco_autonomo(estado["elenco"], t["etapa_atual"])
    _sincronizar_presenca_cena(estado)

    estado["memoria_eventos"].append(f"Etapa '{etapa_encerrada}' concluída. {mensagem_dinamica}")
    estado["historico_cena"].append(
        {
            "tipo": "sistema",
            "texto": f"Avanço de ciclo -> {t['etapa_atual']} (Semana {t['semana']}, Dia {t['dia']}). {mensagem_dinamica}".strip(),
            "detalhe": None,
        }
    )

    _garantir_reputacao_elenco(estado)
    _guardar_save_isolado(pid, estado, estado["save_id"])
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


@app.route("/api/evoluir-atributos", methods=["POST"])
def api_evoluir_atributos():
    pid = _obter_player_id()
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400

    dados = request.get_json(force=True) or {}
    aumentos_raw = dados.get("aumentos") or {}
    aumentos = {k: int(v) for k, v in aumentos_raw.items() if k in ATRIBUTOS_PADRAO}

    ok, msg = adicionar_pontos_evolucao(estado, aumentos)
    if not ok:
        return jsonify({"ok": False, "erro": msg}), 400

    estado["historico_cena"].append(
        {
            "tipo": "sistema",
            "texto": f"{estado['personagem']['nome']} adicionou pontos de evolução aos atributos.",
            "detalhe": None,
        }
    )
    _guardar_save_isolado(pid, estado, estado["save_id"])
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


@app.route("/api/salvar", methods=["POST"])
def api_salvar():
    pid = _obter_player_id()
    estado = SESSOES_JOGADORES.get(pid)
    if estado is None:
        return jsonify({"ok": False, "erro": "Nenhuma temporada ativa."}), 400
    dados = request.get_json(force=True) or {}
    nome = (dados.get("save_id") or estado.get("save_id") or "save_atual").strip()
    caminho = _guardar_save_isolado(pid, estado, nome)
    return jsonify({"ok": True, "caminho": caminho, "pacote": _pacote_estado(pid)})


@app.route("/api/carregar", methods=["POST"])
def api_carregar():
    pid = _obter_player_id()
    dados = request.get_json(force=True) or {}
    save_id = (dados.get("save_id") or "").strip()
    if not save_id:
        return jsonify({"ok": False, "erro": "Selecione um save para carregar."}), 400
    try:
        estado = _carregar_save_isolado(pid, save_id)
        _garantir_reputacao_elenco(estado)
        _sincronizar_presenca_cena(estado)
        SESSOES_JOGADORES[pid] = estado
        _marcar_sessao_ativa(pid, estado.get("save_id", save_id))
        return jsonify({"ok": True, "pacote": _pacote_estado(pid)})
    except FileNotFoundError:
        return jsonify({"ok": False, "erro": "Save não encontrado."}), 404


@app.route("/api/importar-save", methods=["POST"])
def api_importar_save():
    pid = _obter_player_id()
    dados = request.get_json(force=True) or {}
    estado = dados.get("estado")
    if not isinstance(estado, dict) or "personagem" not in estado or "temporada" not in estado:
        return jsonify({"ok": False, "erro": "Arquivo de save inválido."}), 400
    save_id = estado.get("save_id") or f"importado_{random.randint(1000, 9999)}"
    _garantir_reputacao_elenco(estado)
    _sincronizar_presenca_cena(estado)
    SESSOES_JOGADORES[pid] = estado
    _guardar_save_isolado(pid, estado, save_id)
    _marcar_sessao_ativa(pid, save_id)
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


@app.route("/api/apagar-save", methods=["POST"])
def api_apagar_save():
    pid = _obter_player_id()
    dados = request.get_json(force=True) or {}
    save_id = (dados.get("save_id") or "").strip()
    if not save_id:
        return jsonify({"ok": False, "erro": "Save inválido."}), 400
    apagado = _apagar_save_isolado(pid, save_id)
    atual = SESSOES_JOGADORES.get(pid)
    if atual and atual.get("save_id") == save_id:
        SESSOES_JOGADORES[pid] = None
        _limpar_sessao_ativa(pid)
    return jsonify({"ok": apagado, "pacote": _pacote_estado(pid)})


@app.route("/api/voltar-inicio", methods=["POST"])
def api_voltar_inicio():
    pid = _obter_player_id()
    atual = SESSOES_JOGADORES.get(pid)
    if atual is not None:
        _guardar_save_isolado(pid, atual, atual.get("save_id", "save_1"))
        SESSOES_JOGADORES[pid] = None
        _limpar_sessao_ativa(pid)
    return jsonify({"ok": True, "pacote": _pacote_estado(pid)})


if __name__ == "__main__":
    porta = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", debug=False, port=porta)