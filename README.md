# Reality & Romance RPG

Jogo de RPG de reality show (estilo BBB) que roda no navegador: você cria sua personagem, entra na casa e vive uma temporada inteira com narração gerada por inteligência artificial (Google Gemini) — ou no modo local, sem internet para a IA.

## O que tem no jogo

- **Criação de personagem**: nome, idade, profissão, cidade, segredo e estilo de jogo, com distribuição de 15 pontos entre 6 atributos (Sedução, Carisma, Estratégia, Persuasão, Frieza, Drama).
- **Narração por IA**: cada ação sua vira uma cena escrita pelo Gemini (gemini-2.5-flash), com sistema de regras por trás (provas, paredão, alianças, romance). Sem chave de API, o jogo entra em modo de narração local.
- **Termômetro público**: o público da casa avalia sua personagem (-100 a +100), de "Alta Rejeição" a "Fenómeno".
- **Elenco**: participantes gerados com personalidades, segredos e marcas deixadas nas suas cenas.
- **Pulse**: feed social estilo rede social com posts, comentários e métricas da temporada.
- **Confessionário**, **rodadas autônomas da casa**, **progressão de atributos** e **etapas semanais** (Prova do Líder, Festa, Paredão, Eliminação).
- **Saves isolados por jogador**: cada aparelho/jogador tem seus próprios saves e sessão automática.
- **Visual "Glamour Reality"**: tema midnight + dourado, tipografia Playfair Display e animações suaves.

## Tecnologia

- Backend: Python + Flask (`app.py`), regras em `motor_regras.py`, narração em `ia_narrador.py`, elenco em `elenco.py`.
- Frontend: página única em `templates/index.html` (HTML/CSS/JS puro), sem framework.
- IA: SDK `google-genai` (Gemini 2.5 Flash), com fallback offline.
- A chave de API é informada no jogo (menu ⚙) e fica apenas no servidor/session — não está neste repositório.

## Como rodar no computador

1. Instale Python 3.10 ou mais novo.
2. `pip install -r requirements.txt`
3. `python app.py` (ou dê dois cliques em `Jogar.bat` no Windows)
4. Abra http://127.0.0.1:5000

## Observações

- A pasta `saves/` (partidas salvas) fica fora do repositório por ser dado pessoal.
- Versão online para jogar de qualquer lugar: link em preparação (hospedagem em andamento).