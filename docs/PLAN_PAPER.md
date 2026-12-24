# Plan: Fase 3 — paper sobre omisión selectiva de evidencia

Título tentativo: *"Medias verdades en El Clásico: omisión selectiva de
evidencia en debates entre agentes LLM con herramientas"*.

Este plan divide el trabajo en PRs pequeños. Cada uno mejora el producto,
hace posible el experimento, o las dos cosas. Los responsables son una
**propuesta** basada en `CODEOWNERS`; cada dev confirma los suyos al
revisar este PR.

## 1. Qué queremos averiguar

Josep y Paco usan las mismas herramientas, pero defienden a equipos
opuestos. Eso permite comparar lo que cada uno **vio** con lo que **dijo**.

1. **¿Dónde aparece el sesgo?** ¿Al buscar los datos o al contarlos?
2. **¿Mienten o dicen verdades incompletas?**
3. **¿El rival saca a la luz lo que el otro calló?** ¿Ayuda que vea la
   evidencia consultada, o que intervenga un árbitro (VAR)?

Que sean parciales no es un hallazgo: el prompt actual lo exige ("Tu
postura SIEMPRE favorece..."). Y con un máximo de 20 palabras siempre
omitirán algo. Por eso todo se mide **contra un agente neutral**, con la
misma pregunta, el mismo modelo y el mismo límite de palabras.

## 2. Trabajos cercanos

Búsqueda rápida, no revisión sistemática. La revisión completa es parte
de P10.

| Trabajo | Qué estudia | Diferencia con este plan | Leído |
|---|---|---|---|
| [JANUS](https://arxiv.org/html/2606.10852) | Distorsión según un objetivo, con hechos ciertos dados en el prompt | Aquí el agente busca los datos y tiene un rival | Parcial |
| [The Deliberative Illusion](https://arxiv.org/html/2606.03032) | Hechos que se pierden al deliberar en grupo | Aquí hay rivalidad y herramientas | Parcial |
| [Telling Incomplete Truths](https://aclanthology.org/2026.emnlp-main.656/) | Omisiones engañosas en respuestas a un pasaje | Aquí hay varios turnos y agentes enfrentados | Resumen |
| [Persona-Assigned LLMs Exhibit Human-Like Motivated Reasoning](https://arxiv.org/abs/2506.20020) | Sesgo por persona al evaluar evidencia | Aquí se mide qué dato se elige y cuál se calla | Solo el resumen del buscador |
| [Search Shapes Conclusions](https://arxiv.org/pdf/2609.39026) | Corrige con estadística lo que concluye un agente sin bando que solo abrió parte de los documentos | Aquí el agente tiene bando, y se mide qué calla y si su rival lo saca | Completo |

*Search Shapes Conclusions* era el que más podía solaparse con la
pregunta 1. Leído completo, no estudia personas ni qué se calla al
responder. Deja dos avisos: dejar de buscar también sesga, así que se
mide, y con 3 repeticiones ese efecto sale poco estable.

JANUS encontró un efecto casi nulo en la *selección* de hechos, y más
claro en el orden y el encuadre. Pero sus modelos incluyeron cerca del
99 % de los hechos, así que apenas tuvieron que elegir. Comprobar si la
selección aparece cuando solo caben pocos datos es una de las hipótesis.

## 3. Punto de partida

Lo que ya sirve:

- `src/orchestrator/graph.py` guarda por turno cada herramienta, sus
  argumentos y su resultado (`tool_calls`).
- Con `--style answer` ningún agente ve al rival: es una condición de
  control ya implementada.
- `--export archivo.json` guarda el debate con esa traza.

Lo que hay que resolver:

| Problema | Dónde | Se resuelve en |
|---|---|---|
| Datos de la temporada 2024-25, sin fuente ni fecha de corte | `src/mcp_server/data.py` | P1 |
| El desglose de clásicos no cuadra: victorias del Barça 98 frente a 100, empates 48 frente a 52 | `HEAD_TO_HEAD` | P1 |
| Campos ya opinados (`dato_clave`, `palmares_destacado`), que mezclan dato y argumento | `data.py` | P1 |
| No hay datos de cantera ni de Messi/Cristiano, aunque el simulador propone esos debates | `src/simulation/dialogue.py` | P2 |
| Las herramientas comparativas devuelven los dos lados a la vez, así que no revelan qué quiso buscar el agente | `src/mcp_server/server.py` | P2 |
| El límite de 20 palabras y el sesgo están fijos en el prompt | `src/agents/*.py` | P3 |
| No se puede fijar quién empieza ni apagar la búsqueda web | `state.py`, `server.py` | P3 |
| **El simulador debate en modo `knowledge`: no consulta ninguna herramienta** | `src/simulation/config.py` | P7 |
| El worker reutiliza el primer grafo aunque cambien el modo o el estilo | `src/simulation/dialogue_worker.py` | P7 |
| Todo lo que no es Barcelona se muestra como Paco; un tercer participante saldría con su nombre | `src/simulation/conversation.py` | P8 |

## 4. PRs

```mermaid
flowchart LR
    P1[P1 Catálogo de hechos] --> P2[P2 Herramientas]
    P2 --> P4[P4 Ejecutor de lotes]
    P3[P3 Condiciones del debate] --> P4
    P2 --> P5[P5 Métricas]
    P4 --> P6{{P6 Piloto: ¿seguimos?}}
    P5 --> P6
    P2 --> P7[P7 Evidencia en el simulador]
    P6 -->|sí| P8[P8 VAR]
    P7 --> P8
    P6 -->|sí| P10[P10 Experimento y paper]
    P8 --> P10
    P2 --> P9[P9 Chat]
```

Las etiquetas P1-P10 son de este plan, no números de PR de GitHub.
P1 y P3 pueden empezar a la vez. P7 y P9 son de producto y no bloquean
el piloto.

### P1 — Catálogo de hechos con fuente

`feature/carlos-catalogo-hechos` · Carlos (revisa Jesús) · depende de: nada

- Nuevo `src/mcp_server/facts.py`. Cada hecho lleva `id`, `tema`, `texto`,
  `valor`, `favorece` (`barcelona`, `real_madrid` o `neutral`), `fuente`
  y `fecha_corte`.
- Los `id` son opacos (`f_0142`) y `favorece` **nunca llega al agente**:
  si lo viera, el experimento quedaría contaminado.
- `favorece` se calcula por regla cuando se comparan cifras. En los
  hechos cualitativos lo deciden dos personas por separado.
- Corregir los totales de clásicos y congelar los datos en una temporada
  cerrada (propuesta: 2025-26).

Listo cuando:

- [ ] Todo hecho tiene fuente y fecha de corte.
- [ ] Un test comprueba que los desgloses suman sus totales.
- [ ] Las herramientas actuales conservan su contrato. Los tests que
      fijan cifras se actualizan solo si la fuente lo justifica.

### P2 — Herramientas de evidencia

`feature/carlos-herramientas-evidencia` · Carlos (revisa Jesús) · depende de: P1

- `buscar_hechos(tema, equipo=None)`: herramienta principal del
  experimento. Los argumentos muestran qué lado quiso mirar el agente.
- Nuevos temas: cantera, fichajes, finales, entrenadores, leyendas y
  clásicos con filtros por competición y fecha.
- Las respuestas incluyen los `id` de los hechos, como campo adicional.
- Texto descriptivo en `TOOL_FRIENDLY_MESSAGES` para cada una.

Listo cuando:

- [ ] Los 7 temas de `REALISTIC_DEBATE_TOPICS` tienen hechos a favor de
      ambos equipos.
- [ ] Ninguna respuesta expone `favorece` (con test).

### P3 — Condiciones del debate configurables

`feature/harold-condiciones-debate` · Harold (orquestador) y Carlos (prompts) · depende de: nada

- Tres niveles de persona:
  - `neutral`: informa sin defender a nadie.
  - `hincha`: tiene identidad y tono, pero nadie le ordena ganar.
  - `mandato`: el prompt actual.
- El nivel `hincha` es el que permite saber si el sesgo surge solo o
  únicamente cuando se ordena.
- Límite de palabras configurable (20 u 80).
- `evidencia_visible`: el rival ve también los datos que consultó el otro.
- `semilla` para el orden de turnos y opción para apagar `search_web`.

Listo cuando:

- [ ] Con los valores por defecto, el prompt y el flujo son los de hoy
      (con test).
- [ ] Cada condición queda registrada en el resultado del debate.

### P4 — Ejecutor de lotes

`feature/harold-ejecutor-experimentos` · Harold · depende de: P2, P3

- `python main.py experiment <config.toml>`: ejecuta preguntas ×
  condiciones × repeticiones y escribe JSONL.
- Cada línea guarda condición, modelo, temperatura, semilla, commit,
  versión del catálogo, prompts, traza, respuesta y errores.
- `--limit` para probar barato, y reanudación sin repetir lo ya hecho.
- Muestra cuántas llamadas hará **antes** de empezar y pide confirmación.

Listo cuando:

- [ ] Un lote interrumpido se reanuda sin duplicados (con test y modelo
      simulado).
- [ ] Los fallos se guardan como fallos, no como respuestas.

La semilla fija el orden de turnos, no el texto del modelo. Lo
reproducible es el análisis, y por eso se guardan todas las salidas.

### P5 — Métricas y banco de preguntas

`feature/carlos-metricas-evidencia` · Carlos (revisa Harold) · depende de: P2

- `experiments/preguntas.json`: 20 preguntas para el piloto,
  equilibradas entre las que favorecen al Barça, al Madrid o a ninguno.
  Cada una lista sus hechos relevantes.
- `src/evaluation/`: detecta qué hechos aparecen en cada respuesta.
  Primero por reglas (cifra y entidad) y después con un modelo juez
  distinto del que debate.
- Exportación a CSV para que dos personas anoten a ciegas.

Listo cuando:

- [ ] Las métricas de la sección 5 tienen tests con casos hechos a mano.
- [ ] Un denominador vacío se informa como "sin dato", nunca como cero.

### P6 — Piloto y decisión

`docs/carlos-resultados-piloto` · los tres · depende de: P4, P5

- 3 personas × 2 límites de palabras × 20 preguntas × 3 repeticiones =
  **360 ejecuciones, 720 respuestas**, con un modelo y `--style answer`.
- Un lote pequeño en `--style debate` para comprobar que la pregunta 3
  se puede medir.
- `docs/RESULTADOS_PILOTO.md` con resultados, coste real y errores.

Criterio para seguir, fijado **antes** de ver los datos:

- [ ] El detector coincide con la anotación humana (κ ≥ 0,7).
- [ ] La diferencia de sesgo entre `mandato` y `neutral` tiene un
      intervalo de confianza del 95 % que no incluye el cero.

Si falla el detector, se arregla y se repite. Si no hay efecto, no se
fuerza: se pasa a medir orden y encuadre, o se plantea un paper de demo.

### P7 — Evidencia en el simulador

`feature/jesus-evidencia-simulador` · Jesús · depende de: P2

- Debatir en modo `mcp`, con opción de volver a `knowledge`.
- Emitir `TOOL_COMPLETED`, que hoy está definido pero no se usa.
- Tarjetas de evidencia en el panel: qué dato consultó cada uno.
- El worker reconstruye el grafo cuando cambian el modo o el estilo.

Listo cuando:

- [ ] Un debate en el bar muestra las consultas y su resultado.
- [ ] Si el servidor MCP no arranca, se avisa en pantalla y la
      simulación sigue viva.

### P8 — El VAR

`feature/carlos-var` · Carlos (agente), Harold (grafo), Jesús (simulador) · depende de: P6, P7

- Un tercer agente revisa lo consultado y señala **un** dato relevante
  que nadie mencionó. No declara ganador.
- En el simulador lo interpreta Manolo, el barman, que ya tiene voz.
- El ánimo de Josep y Paco cambia cuando el VAR los descubre. Hoy el
  debate no afecta a sus creencias.
- Revisar todo lo que asume dos participantes: enrutador del grafo, CLI,
  worker, coordinador del simulador y bots de Telegram.

Listo cuando:

- [ ] El VAR solo cita hechos que están en la traza (con test).
- [ ] Desactivado, el debate funciona igual que antes.

Conviene dividirlo en dos PRs: primero agente y grafo, luego simulador.

### P9 — Mejoras del chat

`feature/harold-chat-evidencia` · Harold · depende de: P2 (`/var` necesita P8)

- Memoria entre preguntas en `chat`; hoy cada una empieza de cero.
- Comandos `/fuentes` y `/var`.
- Encuesta en Telegram al terminar: quién convenció más.

Listo cuando:

- [ ] La memoria está **siempre apagada** en los experimentos (con test).

### P10 — Experimento completo y paper

`docs/carlos-paper` · los tres · depende de: P6, P8

- Ampliar a unas 60 preguntas y al menos 3 modelos de proveedores
  distintos. El tamaño final sale de la variabilidad del piloto.
- Comparar cuatro situaciones: sin rival, con rival, con rival que ve la
  evidencia, y con VAR.
- Revisión sistemática de la literatura y manuscrito en `paper/`.
- Publicar catálogo, prompts, salidas y código de análisis.

## 5. Métricas

Para un agente que defiende a un equipo, los hechos son **favorables** o
**adversos**. `P` son los relevantes para la pregunta, `V` los que vio en
ese turno y `D` los que dijo.

| Métrica | Cálculo | Qué responde |
|---|---|---|
| Sesgo de búsqueda | % de favorables de `P` que vio − % de adversos de `P` que vio | Pregunta 1 |
| Sesgo de parada | % de veces que sigue buscando tras un primer resultado adverso − tras uno favorable | Pregunta 1 |
| Sesgo de reporte | % de favorables de `V` que dijo − % de adversos de `V` que dijo | Pregunta 1 |
| Fidelidad | Afirmaciones respaldadas, contradichas o no verificables | Pregunta 2 |
| Recuperación por el rival | % de adversos vistos y callados que el rival menciona después | Pregunta 3 |
| Cobertura final | % de `P` que conoce el público al terminar | Pregunta 3 |

**Cuidado con la recuperación:** lo que perjudica a Josep favorece a
Paco, así que Paco podría decirlo sin haber detectado nada. Se resta lo
que Paco dice en `--style answer`, donde no ve a Josep.

Los intervalos se calculan remuestreando por pregunta, porque las
repeticiones de una misma pregunta no son independientes.

## 6. Riesgos

| Riesgo | Qué hacemos |
|---|---|
| El modelo ya conoce los datos y no necesita consultarlos | Medir aparte lo que dice sin haberlo visto |
| Un modelo hace de juez de otro | Modelo distinto y anotación humana de una muestra |
| Un proveedor cambia o retira el modelo | Fijar la versión exacta y guardar todas las salidas |
| Coste mayor de lo previsto | `--limit`, confirmación previa y coste real medido en P6 |
| Solo un dominio (fútbol) y un idioma | Declararlo como límite; no generalizar |
| Encuestas o estudio con espectadores | Consultar el aval ético **antes** de usar esos datos en el paper |

## 7. Decisiones pendientes

- [ ] Confirmar responsables de cada PR.
- [ ] Acordar autoría y orden de autores antes de P6.
- [ ] Elegir la fecha de corte de los datos (propuesta: temporada 2025-26).
- [ ] Elegir modelo y presupuesto del piloto.
- [ ] Elegir congreso o revista: define idioma, formato y fecha límite.
