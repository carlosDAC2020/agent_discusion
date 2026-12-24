# Reparto de tareas (3 devs)

La arquitectura separa el proyecto en 3 frentes independientes, cada uno
con su propia carpeta, para minimizar conflictos entre desarrolladores.

## Dev 1 — Cliente CLI y Orquestador (`src/cli`, `src/orchestrator`)

- `src/cli/main.py`: comandos `chat` (interactivo) y `ask` (una sola
  pregunta), formato de salida con `rich`.
- `src/experiments/`: comando `experiment`, que corre lotes de debates
  (`batch.py` lee el lote, `runner.py` lo corre y guarda los resultados).
- `src/evaluation/`: comando `evaluate`, que mide esos resultados (`detector.py`
  reconoce los hechos dichos, `questions.py` lee el banco, `metrics.py` calcula),
  y como se comprueba (`judge.py` es el modelo juez, `annotation.py` la anotacion
  de dos personas). Sus comandos estan en `src/cli/experiments.py`.
- `src/orchestrator/state.py`: estado inicial del debate, seleccion
  aleatoria del primer turno.
- `src/orchestrator/graph.py`: grafo LangGraph, enrutamiento entre
  agentes, condicion de fin (numero de rondas).
- Pendiente / ideas de extension: historial persistente entre preguntas,
  comando para elegir cuantas rondas debatir, exportar el debate a un
  archivo.

## Dev 2 — Agentes (`src/agents`)

- `src/agents/base_agent.py`: fabrica generica de agente reactivo
  (`create_react_agent`), no deberia necesitar cambios frecuentes.
- `src/agents/barcelona_agent.py` y `real_madrid_agent.py`: prompt de
  sistema (personalidad, tono, sesgo argumentativo), reglas de cuando
  usar herramientas.
- `src/agents/personas.py`: piezas de prompt comunes a los dos segun las
  condiciones del debate (persona `neutral`, limite de palabras).
- Pendiente / ideas de extension: afinar prompts para respuestas mas
  naturales, agregar memoria de argumentos ya usados para no repetirse,
  limitar longitud de respuesta.

## Dev 3 — Servidor MCP y datos (`src/mcp_server`)

- `src/mcp_server/data.py`: fuente de datos (equipos, 24 jugadores, clasicos desde
  2008-09, finales, entrenadores, leyendas, cantera, fichajes y bajas). Temporada 2025-26 ya terminada, congelada al 30/06/2026 y con
  la fuente de cada bloque.
- `src/mcp_server/facts.py`: catalogo de hechos con `id`, para seguir que datos vio
  y que datos dijo cada agente. Su etiqueta `favorece` nunca se muestra a un agente.
- `src/mcp_server/server.py`: definicion de herramientas MCP. Las respuestas llevan
  los `id` de los hechos que muestran (`hechos_parciales` si solo se ve un equipo):
  - `buscar_hechos(tema, equipo=None)`: datos de un tema (temporada, palmares, clasicos,
    finales, plantilla, jugadores, entrenadores, leyendas, cantera, fichajes o estilo).
    Las comparaciones salen siempre completas, aunque se pida un solo equipo.
  - `buscar_clasicos(competicion=None, desde=None, hasta=None)`: clasicos desde 2008-09
    con filtros, y su balance.
  - `get_team_stats(team: str)`: estadisticas, palmares y temporada 2025-26.
  - `get_player_stats(player_name: str)`: estadisticas individuales con soporte de alias/apodos.
  - `compare_players(player_a: str, player_b: str)`: comparativa cara a cara.
  - `get_head_to_head()`: ultimos 5 y 10 clasicos, balance historico y mayores goleadas.
  - `get_head_to_head_summary()`: resumen cuantitativo del historial oficial.
  - `get_trophies_comparison()`: comparativa directa de titulos oficiales entre ambos clubes.
  - `get_injuries_or_squad_status(team: str)`: bajas al terminar la temporada 2025-26.


## Contrato entre partes (para trabajar en paralelo)

- Dev 2 y Dev 3 se comunican solo a traves de las herramientas MCP
  definidas en `server.py` (nombre, argumentos, forma del dict de
  retorno). Cualquier cambio de firma debe avisarse al Dev 2.
- Dev 1 y Dev 2 se comunican solo a traves de `build_reactive_agent` y
  las funciones `get_agent(tools)` expuestas por cada agente — Dev 1 no
  necesita conocer los prompts internos.
- `src/config/settings.py` centraliza variables de entorno (modelo LLM,
  comando de arranque del servidor MCP) para que los 3 devs usen la
  misma fuente de configuracion.

## Como correr el proyecto localmente

```bash
pip install -r requirements.txt
cp .env.example .env   # completar API key del proveedor elegido
python main.py ask "¿Quien tiene mejor delantera esta temporada?"
```

## Fase 2 — Nuevas features por dev

La Fase 1 (scaffold + CLI + agentes + MCP) esta cerrada y mergeada en
`main`. La Fase 2 reparte 3 features independientes, una por dev, cada
una en su propia rama/paquete para seguir trabajando en paralelo sin
pisarse. Ver [`CONTRIBUTING.md`](../CONTRIBUTING.md) para el proceso de
ramas, commits y PRs, y la seccion "Contrato entre partes (Fase 2)" ahi
mismo para el detalle de las interfaces entre modulos.

### Dev Harold — Debate en red social (`src/social/`)

Label: `dev:harold` `area:social` · Issues: #7 (arquitectura + Telegram), #13 (Reddit), #16 (Telegram multi-bot), #18 (Telegram listener)

- [x] Decision de arquitectura (ver `docs/ARCHITECTURE.md#publicacion-en-redes-sociales-srcsocial-fase-2--dev-harold`):
      interfaz `DebatePublisher` + registry por nombre de plataforma, para
      poder sumar redes sociales sin tocar CLI ni orquestador.
- [x] Telegram implementado de punta a punta (issue #7): `--publish-to
      telegram` en `ask`/`chat`, throttle y reintento ante rate-limit.
- [x] Reddit implementado de punta a punta (issue #13): `--publish-to
      reddit`, post inicial + un comentario por turno encadenado como
      reply, formato Markdown.
- [x] Telegram con bot independiente por equipo (issue #16): Josep y Paco
      publican como cuentas de Telegram distintas (no un bot narrando
      ambos lados) — la identidad la da el bot, no una etiqueta de texto.
      Bot narrador aparte para la pregunta inicial (Telegram no deja que
      un bot responda a un mensaje de otro bot, asi que no hay
      reply-chain entre turnos).
- [x] `python main.py listen` (issue #18): escucha el chat de Telegram,
      cualquiera escribe `/debate <pregunta>` y dispara el debate solo,
      sin correr la CLI a mano.
- [ ] Discord y Bluesky: clase publisher creada (cumple la interfaz) pero
      `publish()` todavia no implementado — mismo contrato, sin rediseño,
      se implementan cuando toque.
- Reutiliza el debate ya orquestado, no reimplementa logica de turnos.
- Credenciales de cada red social en `.env` / `src/config/settings.py`,
  mismo patron que las demas API keys.

### Dev Jesus — Debate en audio/video (`src/voice/`)

Rama: `feature/jesus-voice-video-debate` · Label: `dev:jesus` `area:audio-video`

- Convertir cada turno de texto del debate en audio (TTS) y,
  opcionalmente, video (avatar/subtitulos).
- Debe ser un modulo opcional: el flujo de texto por CLI (`ask`/`chat`)
  sigue funcionando sin tener instaladas las dependencias de audio/video.
- Definir el punto de enganche exacto (mismo lugar de donde Harold toma
  el texto de cada turno) para no duplicar logica de consumo del debate.
- Entregable minimo: comando o flag que genera un archivo de audio (o
  video) por turno o del debate completo.

### Dev Carlos — Personalidad y sesgo de los agentes (`src/agents/`)

Rama: `feature/carlos-agent-personality` · Label: `dev:carlos` `area:agent-personality`

- Expandir `SYSTEM_PROMPT` de cada agente: dialecto/regionalismos propios
  del hincha de cada equipo, frases caracteristicas, sesgo personal mas
  marcado (sin dejar de reconocer meritos del rival, regla ya vigente).
- Mantener la forma de la respuesta del agente sin cambios (o avisar en
  el PR si cambia, ya que Harold y Jesus consumen ese texto).
- Entregable minimo: prompts actualizados + verificacion manual de que
  el tono/dialecto se nota en un debate completo (`python main.py ask`).

## Labels usados en GitHub

- Dev responsable: `dev:harold`, `dev:jesus`, `dev:carlos`.
- Area: `area:social`, `area:audio-video`, `area:agent-personality`.
- Tipo: labels estandar de GitHub (`enhancement`, `bug`, `documentation`).
