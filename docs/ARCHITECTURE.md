# Arquitectura

## Vista general

```mermaid
flowchart LR
  U[Persona] --> C[Cursor: /sindri.*]
  U --> CLI[CLI sindri]
  C --> CLI
  CLI --> CFG[config: sindri.yaml + perfiles]
  CLI --> CORE[core: features, Work Units, trazabilidad]
  CLI --> INT[integrations: cursor]
  CORE --> S[(specs/)]
  INT --> F[(.cursor/ y .sindri/)]
```

- `config/` valida y resuelve la configuración. No conoce features ni agentes.
- `core/` contiene el flujo. No conoce lenguajes ni agentes.
- `integrations/` convierte la configuración y los prompts en archivos para un agente.
- `commands/` y `cli.py` conectan todo con la terminal.
- `prompts/`, `templates/` y `profiles/` son contenido, no código.

## Decisiones

| Decisión | Motivo | Alternativa descartada |
|---|---|---|
| CLI en Python | No depende de Bash ni del sistema, y se puede probar | Bash: no cubría Windows y tenía una inyección de comandos |
| Una sola dependencia, PyYAML | Menos riesgo y mantenimiento | Pydantic, Click, Jinja: no hacían falta |
| Perfiles como datos | Una tecnología nueva no toca el núcleo ni ejecuta código | Plugins en Python |
| Comandos sin shell | Evita inyecciones y diferencias entre sistemas | `shell=True` |
| Manifiesto con hashes | Permite saber con certeza qué es del usuario | Marcadores dentro de los archivos |
| La IA redacta y la CLI comprueba | Una comprobación determinista se puede repetir | Pedir al agente que se verifique solo |
| Un único `work-units.json` | Una sola fuente de estado | Un archivo por unidad |
| Aprobación ligada a un hash del alcance | Aprobar algo y ejecutar otra cosa se detecta | Un campo `approved: true` |
| La política de riesgo no conoce al clasificador | Cambiar cómo se clasifica no puede relajar un control | Una sola puntuación con el riesgo como un factor más |
| Prompts neutros | Se reutilizan con otros agentes | Prompts escritos solo para Cursor |

## Trazabilidad

```text
FR-001 (spec.md) → T001 (tasks.md) → WU-001 (work-units.json) → archivos → tests
```

`sindri check` falla si un requisito no tiene tarea, si una tarea no pertenece a un Work Unit, si algo
apunta a un identificador que no existe o si falta un archivo. Comprueba que el test exista y que la
suite pase; que ese test demuestre el requisito se valora en la revisión.

Una aprobación nueva guarda también la huella de requisitos, escenarios y archivos. Si esa huella
cambia, la implementación y la reparación se detienen. `/sindri.fix` repara un defecto del alcance
ya aprobado y deja review y validación obsoletos hasta nueva evidencia. La CLI no decide si un test
demuestra el invariante.

## Elección de estrategia

```text
evaluación → observación del repositorio → política obligatoria → clasificador → elección manual → decisión
```

`core/routing/` separa cada paso. La política fija qué estrategias se permiten; el clasificador y la
persona solo eligen entre ellas. Los detalles están en [ROUTING.md](ROUTING.md).

## Fast Track

`core/workflows/` guarda un registro por petición. ODD usa ese registro. SDD y Factory apuntan al
flujo de features y Work Units que ya existía. El preset es una lista ordenada de etapas conocidas.
La aprobación es un hash del alcance y del preset. Ver [FAST_TRACK.md](FAST_TRACK.md) y
[FACTORY.md](FACTORY.md).

## Contexto acotado

`sindri context` conserva la salida anterior. `--bundle` reutiliza esas reglas y agrega solo los
archivos del alcance, dentro de un presupuesto. Ver [CONTEXT.md](CONTEXT.md).

## Instalación

Para cada archivo, `core/installer.py` compara tres hashes: el del disco, el del manifiesto y el de la
versión nueva.

| Situación | Acción |
|---|---|
| No existe | Crear |
| Es igual a la versión nueva | Nada |
| Está como Sindri lo dejó | Actualizar, o borrar si ya no se usa |
| Es del usuario o fue editado | Respetar e informar |

La escritura de cada archivo es atómica.

## Seguridad

- Las rutas de la configuración y de los Work Units no pueden salir del proyecto, ni con enlaces
  simbólicos.
- YAML se lee con `safe_load`.
- Solo se ejecutan los comandos de `sindri.yaml` y de los perfiles.
- No hay conexiones de red ni telemetría.
- **Límite**: Sindri no aísla los comandos ni al agente. Los archivos de un Work Unit son un acuerdo
  que se comprueba en la revisión, no una barrera técnica.

## Agregar otro agente

Un adaptador es una función que recibe la configuración y devuelve `{ruta: contenido}`:

1. Crea `integrations/<agente>/__init__.py` con `files(config)`.
2. Regístrala en `INTEGRATIONS`, en `integrations/__init__.py`.
3. Agrega su valor por defecto en `integrations`, en `config/schema.py`.

La instalación, la actualización y la desinstalación son comunes. Hoy solo existe el de Cursor.
