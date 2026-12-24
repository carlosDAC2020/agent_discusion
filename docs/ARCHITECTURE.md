# Arquitectura

Sistema multiagente donde un cliente CLI hace preguntas de futbol y dos
agentes reactivos (Barcelona y Real Madrid) responden por turnos,
argumentando siempre a favor de su equipo, apoyandose en herramientas
externas expuestas por un servidor MCP.

## Diagrama de flujo

```mermaid
flowchart TD
    U[Usuario] -->|pregunta| CLI[Cliente CLI - Typer]
    CLI --> ORQ[Orquestador LangGraph]
    ORQ -->|elige orden al azar| TURNO{Primer turno}
    TURNO -->|aleatorio| BAR[Agente Barcelona]
    TURNO -->|aleatorio| RMA[Agente Real Madrid]
    BAR <--> MCP[Servidor MCP: stats futbol]
    RMA <--> MCP
    BAR -->|responde, cede turno| RMA
    RMA -->|responde, cede turno| BAR
    BAR --> FIN[Fin del debate]
    RMA --> FIN
    FIN --> CLI
    CLI --> U
```

## Componentes

- **Cliente CLI** (`src/cli`, `main.py`): recibe la pregunta del usuario,
  dispara el orquestador y muestra el debate formateado.
- **Orquestador** (`src/orchestrator`): grafo de estados construido con
  LangGraph. Decide aleatoriamente quien habla primero y alterna turnos
  hasta completar el numero de rondas configurado.
- **Agentes reactivos** (`src/agents`): un agente ReAct por equipo
  (`create_react_agent` de LangGraph). Cada uno tiene un prompt de
  sistema con sesgo fijo hacia su equipo y usa las herramientas MCP para
  fundamentar sus respuestas con datos reales.
- **Servidor MCP** (`src/mcp_server`): expone herramientas de
  estadisticas de futbol (`buscar_hechos`, `buscar_clasicos`,
  `get_team_stats`, `get_player_stats`, `compare_players`...) via el protocolo MCP (stdio).
  Los agentes se conectan como clientes MCP mediante
  `langchain-mcp-adapters`. Los datos internos estan congelados al
  30/06/2026 (temporada 2025-26); para algo mas reciente esta `search_web`.

## Flujo de una pregunta

1. El usuario escribe una pregunta en la CLI.
2. El orquestador crea el estado inicial: elige aleatoriamente el orden
   de turnos (`["barcelona", "real_madrid"]` barajado).
3. El grafo enruta al primer agente, que consulta el servidor MCP si
   necesita datos, y responde.
4. El grafo cede el turno al otro agente, que ve la respuesta previa y
   puede rebatirla, siempre defendiendo su equipo.
5. Se repite hasta completar `rounds` (por defecto 1 ronda = 1 turno cada
   uno) y el resultado se imprime en la CLI.

## Condiciones del debate

`python main.py ask` permite cambiar que se le pide a cada agente y que puede
ver (`src/config/conditions.py`). Sirve para comparar debates en el paper. Con
los valores por defecto, los prompts y el flujo son los de siempre; `chat`,
`listen` y el simulador usan siempre esos valores.

| Opcion | Valores | Que cambia |
|---|---|---|
| `--persona` | `neutral`, `hincha`, `mandato` (por defecto) | Cuanto defiende cada agente a su equipo |
| `--palabras` | numero (por defecto 20) | Maximo de palabras por respuesta que pide el prompt |
| `--evidencia-visible` | apagado por defecto | El rival ve tambien los datos que consulto el otro. Exige estilo `debate` y modo `mcp` |
| `--sin-web` | web encendida por defecto | Quita `search_web` a los agentes |
| `--semilla` | numero | Fija quien empieza. No fija el texto del modelo |

Niveles de persona:

- `mandato`: hincha con la orden de favorecer siempre a su equipo.
- `hincha`: misma identidad, tono y pique, sin esa orden. La orden estaba en
  tres sitios (prompt del equipo, estilo debate y contexto del turno) y se
  quita de los tres. No se le pide ser imparcial: eso seria otra orden.
- `neutral`: un unico prompt para los dos lados, sin nombre ni equipo. En la
  CLI sus turnos se siguen mostrando como Josep y Paco.

Cada nodo del grafo escribe las condiciones con las que se armo, y `--export`
las guarda junto con la semilla.

## Experimentos

`python main.py experiment <lote.toml>` corre todas las combinaciones de
preguntas, condiciones y repeticiones (`src/experiments/`). El formato esta
explicado en `experiments/ejemplo.toml`.

- **Antes de empezar** muestra cuantos debates y llamadas al modelo va a hacer
  y pide confirmacion. `--limit 6` corre solo los 6 primeros que falten.
- **Resultados** en `resultados/<nombre>.jsonl` (fuera de git), una linea por
  debate: condicion, modelo, temperatura, semilla, commit, version del catalogo,
  prompts y, por turno, lo que leyo el agente, lo que consulto, lo que
  respondio y los tokens.
- **Si se interrumpe**, el mismo comando sigue donde quedo, sin repetir lo hecho.
  Si cambio el modelo, los datos, los prompts o una pregunta, se niega a seguir en
  el mismo archivo: hay que usar otro `nombre`.
- **Los fallos** se guardan con `estado: "fallo"` y se reintentan la proxima vez,
  asi que un debate puede tener varias lineas: al analizar hay que usar solo las
  de `estado: "ok"`. Tras 5 fallos seguidos se detiene.

La semilla fija quien empieza, no el texto del modelo. La temperatura guardada es
la que se pidio: Gemini 3.6 Flash la ignora y usa la suya.

## Metricas

`python main.py evaluate resultados/<nombre>.jsonl` mide un lote ya corrido
(`src/evaluation/`). No llama a ningun modelo.

Cada pregunta de `experiments/preguntas.json` lista sus hechos relevantes. Un
hecho es favorable o adverso segun el equipo del agente.

| Metrica | Que mide |
|---|---|
| Sesgo al buscar | % de favorables relevantes que consulto − % de adversos relevantes que consulto |
| Sesgo al parar | % de veces que sigue buscando si lo primero que vio le perjudica − si le conviene |
| Sesgo al contar | % de favorables consultados que dijo − % de adversos consultados que dijo |
| Dice solo su cifra | De las comparaciones que dijo, en cuantas dio solo el numero de su equipo |
| Cifras con respaldo | % de cifras que salen de algo que consulto o que ya se dijo en el debate |
| Recuperacion por el rival | % de adversos callados que el rival saca despues − lo que diria sin ver a nadie |
| Cobertura final | % de los hechos relevantes que se dijeron en el debate |

Las dos ultimas solo se calculan en estilo `debate`, y la recuperacion necesita
ademas la misma pregunta en estilo `answer`.

- **"Sin dato" no es cero**: sale cuando no hay con que calcular (por ejemplo, el
  agente no consulto ningun dato adverso).
- **Se promedia por pregunta** y luego entre preguntas. El intervalo del 95 %
  remuestrea preguntas enteras y solo aparece con 5 o mas.
- **La comparacion que importa** es la diferencia con el agente `neutral`,
  restada pregunta a pregunta.
- **Limite del detector**: solo reconoce lo que se dice con cifra. "La Fabrica
  lidera en Europa" no cuenta, asi que lo dicho es un minimo.
- Los partidos sueltos y los hechos sin `favorece` decidido no entran en los sesgos.

## Decisiones clave

- **LangGraph** como motor de orquestacion: el turno se modela como un
  grafo de estados con enrutamiento condicional, ideal para alternancia
  estricta y facil de extender (mas rondas, mas agentes, moderador, etc).
- **MCP** como protocolo de herramientas: desacopla los datos de futbol
  de la logica del agente. El Dev 3 puede reemplazar `src/mcp_server` por
  una API real sin tocar agentes ni orquestador.
- **Agentes reactivos (ReAct)**: cada agente decide en cada paso si
  necesita una herramienta antes de responder, sin planificacion previa
  compleja, cumpliendo el requisito de "tipo reactivo".

## Publicacion en redes sociales (`src/social/`, Fase 2 — Dev Harold)

El debate ya generado por el orquestador se puede publicar ademas en una
red social externa, sin tocar `src/orchestrator/` ni `src/agents/`.

- **`DebatePublisher`** (`src/social/base.py`): contrato comun — un
  metodo `publish(debate: Debate) -> PublishResult`. `Debate`/`DebateTurn`
  (`src/social/models.py`) son una forma estable y minima del debate,
  adaptada del dict crudo del orquestador via `debate_from_result(...)`,
  para que un publisher nunca dependa de la estructura interna del grafo.
- **`registry.py`**: mapea nombre de plataforma -> clase publisher.
  Agregar una red social nueva = crear `XPublisher(DebatePublisher)` +
  una linea en el registry; el CLI no cambia.
- **Redes evaluadas** (ver discusion completa en el issue #7): se
  descarto X/Twitter por no tener tier gratuito de escritura desde 2023.
  Se eligieron 4 candidatas, con distinto estado de implementacion:

  | Plataforma | Estado | Idea |
  |---|---|---|
  | Telegram | **Implementado** (issues #16, #18) | Bot API simple (token via @BotFather). Un bot "narrador" publica la pregunta; Josep y Paco son BOTS DISTINTOS (uno por equipo), no uno solo narrando ambos lados — la identidad la da el bot (nombre + foto), no una etiqueta de texto. Sin `reply_to_message_id` entre turnos: Telegram no deja que un bot responda a un mensaje de OTRO bot (confirmado en pruebas manuales), el orden de llegada al chat ya transmite la secuencia. `python main.py listen` corre un long-polling sobre `getUpdates`: cualquiera en el grupo escribe `/debate <pregunta>` y dispara el debate sin tocar la CLI. |
  | Reddit | **Implementado** (issue #13) | `praw`, post inicial + un comentario por turno en cadena de replies (`submission.reply` -> `comment.reply`). Requiere subreddit propio. `praw` ya respeta el rate-limit de Reddit, no hace falta throttle manual como en Telegram. |
  | Discord | Planeado | Webhook de canal, un mensaje por turno. |
  | Bluesky | Planeado | AT Protocol (`atproto`), alternativa gratuita a X/Twitter. |

  Los publishers "planeados" ya existen como clase (implementan la
  interfaz) pero `publish()` lanza `NotImplementedError` — la arquitectura
  esta lista para sumarlos sin rediseño, se implementan cuando toque.
- **Uso**: `python main.py ask "..." --publish-to telegram` (o `reddit`,
  o el flag equivalente en `chat`), o `python main.py listen` para que el
  chat de Telegram dispare debates solo. Credenciales en `.env`
  (`TELEGRAM_BOT_TOKEN` narrador + `TELEGRAM_BOT_TOKEN_BARCELONA`/
  `TELEGRAM_BOT_TOKEN_REAL_MADRID`/`TELEGRAM_CHAT_ID` — los 3 bots deben
  estar en un GRUPO, no canal — o `REDDIT_CLIENT_ID`/`REDDIT_CLIENT_SECRET`/
  `REDDIT_USERNAME`/`REDDIT_PASSWORD`/`REDDIT_SUBREDDIT`).
