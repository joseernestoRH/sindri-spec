# Sindri-Spec

**Adaptive Agentic Software Development Framework**

*Forge with purpose. Build with precision.*

Sindri-Spec adapta el proceso de desarrollo asistido por IA a la complejidad y al riesgo de cada
requerimiento. Un cambio pequeño no necesita la misma ceremonia que una funcionalidad crítica o
un sistema completo; ambos necesitan un alcance claro, controles de calidad y evidencia.

Desde un único comando en Cursor, `/sindri.run`, el agente evalúa el cambio y Sindri recomienda
ODD, SDD o Software Factory. La decisión, las aprobaciones y la validación quedan registradas en
el proyecto.

El nombre viene de Sindri, el artesano de la mitología nórdica que forjó Mjölnir.

## ¿Por qué Sindri-Spec?

- **Proceso proporcional al cambio:** evita generar especificaciones, planes y tareas innecesarios
  para requerimientos simples.
- **Calidad y seguridad por diseño:** la política de riesgo obliga a usar un flujo estructurado
  cuando el cambio es sensible, ambiguo o insuficientemente evaluado.
- **Contexto acotado:** entrega al agente las reglas, archivos y pruebas relevantes dentro de un
  presupuesto configurable, sin omitir los controles obligatorios.
- **Aprobación y trazabilidad:** registra qué se acordó, qué se implementó y qué pruebas se
  ejecutaron realmente. Si cambia el alcance aprobado, se debe aprobar de nuevo.
- **Flexible:** 12 perfiles tecnológicos incluidos, perfiles y workflows YAML propios, y soporte
  para monorepos.
- **Integración segura:** instalación idempotente en Cursor, sin sobrescribir archivos propios
  o modificados por el usuario de forma predeterminada.
- **Local y sin telemetría:** CLI Python con una sola dependencia de ejecución (PyYAML).
  La CLI ejecuta los comandos configurados sin shell.

## Cómo funciona

```mermaid
flowchart TD
    A["Requerimiento · /sindri.run"] --> B["Evaluación del agente: alcance, complejidad, evidencia y riesgo"]
    B --> C{"Strategy Router"}
    C -->|Cambio pequeño y seguro| D["ODD · quick"]
    C -->|Cambio complejo o sensible| E["SDD · structured"]
    C -->|Sistema amplio o flujo de equipo| F["Factory · factory / team"]
    D --> G["Aprobación del alcance"]
    E --> G
    F --> G
    G --> H["Implementación según el workflow"]
    H --> I["Validación y revisión"]
    I --> J["Entrega y preparación del PR"]
    H -. "ODD fuera de alcance o nuevo riesgo" .-> E
```

| Estrategia | Cuándo utilizarla | Artefactos |
| --- | --- | --- |
| **ODD — Outcome-Driven Development** | Correcciones pequeñas, claras, locales y de bajo riesgo | Un registro de cambio con alcance, aceptación, aprobación y evidencia |
| **SDD — Spec-Driven Development** | Funcionalidades complejas, contratos, datos sensibles, migraciones o incertidumbre | Especificación, plan, tareas, Work Units y evidencias |
| **Software Factory** | Sistemas amplios, cambios de varios módulos o workflows predefinidos de un equipo | Etapas configurables, hitos y los artefactos reutilizados de SDD |

El router aplica primero la política de riesgo y luego recomienda según el tamaño del cambio.
Una evaluación incompleta no equivale a un cambio seguro. Una elección explícita no puede
desactivar los controles obligatorios.

**El agente y la CLI tienen responsabilidades distintas:** Cursor inspecciona el repositorio,
evalúa los requerimientos y redacta los artefactos; `sindri` comprueba la política, los formatos,
las aprobaciones registradas, la trazabilidad y la evidencia de ejecución.
El router es determinista y no llama a un modelo ni a la red. No verifica por sí solo que todas
las afirmaciones de la evaluación del agente sean ciertas.

## Instalación rápida

Requisitos: Python 3.9 o posterior, [pipx](https://pipx.pypa.io), Git y Cursor para la integración
con el agente.

```bash
git clone https://github.com/joseernestoRH/sindri-spec.git sindri-spec
pipx install ./sindri-spec
sindri --version
sindri preset list
```

Si no encuentras el comando, ejecuta `pipx ensurepath` y abre una nueva terminal.
La CLI se instala una vez y puede utilizarse en cualquier proyecto.

> Sindri-Spec aún no está publicado en PyPI. Las funcionalidades adaptativas están en la rama
> principal y se documentan en la sección Unreleased del [CHANGELOG](CHANGELOG.md).

### Empezar un proyecto desde cero

```bash
mkdir mi-proyecto
cd mi-proyecto
git init -b main

sindri init
sindri profile list
```

Si ya conoces el stack, puedes elegir un perfil al inicializar (por ejemplo,
`sindri init --profile go` en lugar de `sindri init`). Si aún no lo has decidido, configúralo
después en `sindri.yaml` y ejecuta:

```bash
sindri configure
sindri doctor
```

Abre la raíz del proyecto en Cursor y define sus principios. Por ejemplo:

```text
/sindri.constitution Define los principios de arquitectura, seguridad,
testing, documentación y revisión del proyecto. Pide aclaraciones sobre
las decisiones técnicas pendientes antes de finalizar.
```

Revisa la configuración y la constitución generadas antes de guardarlas en Git. Para un proyecto
nuevo, crea el commit inicial antes de iniciar un flujo que necesite crear una rama de feature.

```bash
git add sindri.yaml .cursor .sindri
git commit -m "chore: initialize Sindri-Spec"
```

En Cursor, presenta la idea del producto:

```text
/sindri.run Quiero construir una plataforma de monitoreo de endpoints
con una API, un dashboard y alertas. Ayúdame a definir usuarios, MVP,
criterios de aceptación, arquitectura y riesgos. Recomienda el workflow
apropiado y espera mi aprobación antes de implementar.
```

Para implementar las Work Units aprobadas, `/sindri.implement` hace la siguiente. `--all` las
recorre en orden y `--resume` continúa una ejecución interrumpida. `--parallel` solo muestra
candidatas: este adaptador no ejecuta unidades en paralelo. Si la revisión encuentra un defecto del
alcance ya aprobado, `/sindri.fix` lo repara sin crear otra Work Unit ni mover el criterio de aceptación.

Para un sistema completo de varios módulos, Factory es una opción habitual; para un proyecto
pequeño, SDD puede ser suficiente. La decisión se basa en la evaluación, no únicamente en la frase.
Si aún no existe el código, algunos avisos de `doctor` sobre rutas y herramientas serán esperables.

### Integrar un proyecto existente

Desde la raíz del repositorio, parte de una rama de trabajo y un árbol Git limpio:

```bash
sindri init --dry-run
sindri init
sindri configure --show
sindri doctor
```

Para buscar también módulos en un monorepo, usa `sindri init --modules --dry-run` y, después de
revisar el resultado, `sindri init --modules` en lugar de la inicialización normal.

Revisa los perfiles y comandos detectados en `sindri.yaml`. Sindri preserva las reglas y comandos
de Cursor existentes, pero es necesario resolver posibles contradicciones entre ambos conjuntos de
reglas. Si ya tienes una constitución o especificaciones, consérvalas y adapta la constitución de
Sindri (`.sindri/constitution.md`) a los acuerdos del proyecto.

Puedes utilizar `/sindri.discover` para conocer el código existente antes de comenzar.

Guarda `sindri.yaml`, la integración de `.cursor/` y los archivos compartidos de `.sindri/` en Git,
respetando los archivos ignorados. Consulta la [integración con Cursor](docs/CURSOR_INTEGRATION.md).

## Uso diario: un comando de entrada

En el chat de Cursor, describe el requerimiento con `/sindri.run`.

| Ejemplo de requerimiento | Recomendación habitual |
| --- | --- |
| `/sindri.run Corregir un texto incorrecto del dashboard` | ODD, si el alcance está demostrado |
| `/sindri.run Agregar autorización por roles a la API` | SDD |
| `/sindri.run Crear un sistema con API, consola web e infraestructura` | Factory |

El agente debe inspeccionar el repositorio y presentar la decisión, su alcance y los controles
antes de solicitar aprobación. Si faltan datos relevantes, se deben aclarar.

### ODD: Fast Track

```text
Assess → Approve → Implement → Validate → Review → Deliver
```

ODD no crea `spec.md`, `plan.md`, `tasks.md` ni Work Units. Utiliza un registro
`.sindri/workflows/WF-001/change.json` (el identificador es un ejemplo) con la evidencia del cambio.

Si aparecen archivos fuera del alcance, riesgos, nuevas dependencias o módulos, contratos o dos
fallos de validación, el workflow se pausa y la aprobación se invalida. Puede escalar a SDD
conservando el trabajo y la evidencia; no hay rollback automático.

Consulta [Fast Track](docs/FAST_TRACK.md) para el recorrido completo.

### SDD: desarrollo estructurado

Una vez definida la constitución del proyecto, el proceso SDD continúa con:

```text
Specify → Clarify → Plan → Tasks → Implement → Validate → Review → Deliver
```

Después de que el router recomiende SDD, continúa con los comandos específicos de cada etapa:
`/sindri.specify`, `/sindri.clarify`, `/sindri.plan`, `/sindri.tasks`,
`/sindri.implement`, `/sindri.validate`, `/sindri.review` y `/sindri.deliver`.

También puedes iniciar SDD directamente con `/sindri.specify`. Los Work Units delimitan el trabajo
aprobado y `sindri trace` relaciona requisitos, tareas, archivos y tests.

Ejemplo: [go-service](examples/go-service/specs/001-daily-limit/spec.md).

### Software Factory: workflows configurables

Sindri incluye estos presets:

| Preset | Estrategia | Uso |
| --- | --- | --- |
| `quick` | ODD | Cambios rápidos |
| `structured` | SDD | Desarrollo estructurado |
| `factory` | Factory | Proyectos amplios y trabajo por hitos |
| `team` | Factory | Ejemplo de proceso de equipo |

```bash
sindri preset list
sindri preset show factory
```

Crea un preset propio en `.sindri/workflows/<id>.yaml` o configura el predeterminado en
`sindri.yaml`:

```yaml
adaptive:
  workflow: team
```

El preset predeterminado se aplica solo si coincide con la estrategia aceptada. Un preset declara
etapas conocidas, artefactos, gates y aprobaciones; no puede quitar los controles obligatorios ni
introducir comandos de ejecución arbitraria. Factory reutiliza SDD y sus Work Units.

Consulta [Software Factory](docs/FACTORY.md) para definir un preset y ejecutarlo con
`sindri start --input evaluacion.json --workflow team`.

## Configuración y monorepos

Ejemplo para una aplicación con backend Go y frontend Next.js:

```yaml
version: 1
project:
  name: mi-plataforma
architecture:
  style: hexagonal
modules:
  - name: backend
    path: backend
    profiles: [go]
  - name: frontend
    path: frontend
    profiles: [nextjs, typescript]
adaptive:
  preference: auto
  sensitive_paths:
    - infrastructure
```

Adapta las rutas y los comandos a tu código. Cada módulo ejecuta sus comandos dentro de su
carpeta. Ejecuta `sindri configure` y `sindri doctor` después de editar el YAML.
Consulta [Configuración](docs/CONFIGURATION.md) y [Perfiles propios](docs/CUSTOM_PROFILES.md).

## Ahorro de contexto y evidencia

Para reducir el contexto innecesario, Sindri puede construir un paquete acotado con las reglas
obligatorias, la constitución, los archivos solicitados, sus pruebas y contratos cercanos.
Por ejemplo, en un proyecto que contiene `src/pricing/discount.py`:

```bash
sindri context --bundle --path src/pricing/discount.py
sindri benchmark
```

El presupuesto es configurable; si los controles obligatorios no caben, el comando falla en vez
de omitirlos. El benchmark compara estimaciones del contexto amplio y adaptativo en casos de
prueba. **Los tokens estimados (bytes UTF-8 / 4, redondeados hacia arriba) no son consumo real de
Cursor ni un ahorro de costos medido.**

Las métricas locales son opcionales y están desactivadas por defecto. Con `metrics.enabled: true`
se guardan resúmenes locales sin el contenido de los prompts ni de los archivos. El uso real de
tokens solo consta cuando se proporciona el valor observado.

Consulta [Presupuesto de contexto](docs/CONTEXT.md).

## Referencia rápida de comandos

| Comando | Función |
| --- | --- |
| `/sindri.run` (Cursor) | Evaluar un requerimiento e iniciar el workflow adecuado |
| `/sindri.constitution` (Cursor) | Definir los principios del proyecto |
| `/sindri.specify` (Cursor) | Iniciar directamente un flujo SDD |
| `sindri route --input evaluacion.json` | Recomendar sin iniciar un workflow |
| `sindri start --input evaluacion.json` | Abrir el workflow y esperar aprobación |
| `sindri workflow list`, `sindri workflow show` | Consultar workflows |
| `sindri start --resume WF-001` | Reanudar un workflow existente |
| `sindri run test` | Ejecutar el comando test configurado, no es lo mismo que `/sindri.run` |
| `sindri status`, `sindri check`, `sindri trace` | Consultar avance, controles y trazabilidad |
| `sindri validate` | Ejecutar las validaciones configuradas |

Una frase sola en `sindri route` deja los riesgos desconocidos y lleva al flujo conservador.
Para una evaluación completa, sigue el [formato de entrada del router](docs/ROUTING.md).
La [referencia de comandos](docs/COMMANDS.md) documenta todas las opciones y artefactos.

## Actualizar una instalación

Desde el directorio que contiene el clon de Sindri-Spec, trae los cambios y reinstala la CLI:

```bash
git -C sindri-spec pull --ff-only
pipx install --force ./sindri-spec
```

Después, desde la raíz de cada proyecto:

```bash
sindri update --dry-run
sindri update
sindri doctor
```

Por defecto, se conservan tu configuración, especificaciones y archivos personalizados.

## Alcance actual y límites

- La integración con agentes disponible es Cursor. La CLI es local; no incluye una aplicación
  de escritorio ni un orquestador autónomo de agentes paralelos.
- Factory es una secuencia de etapas configurables, no un motor genérico de workflows o plugins.
- Los controles de aprobación deben complementarse con los permisos de terminal de Cursor:
  la CLI no distingue si una orden de aprobación la ejecutó una persona o el agente.
- Las reglas de texto guían al agente; no son un sandbox del editor.
- Sindri prepara la entrega, pero las decisiones de commit, push, merge y despliegue siguen
  bajo control humano.
- La integración adaptativa en sesiones reales de Cursor y la medición de consumo real de
  tokens siguen siendo objetivos de validación.

## Documentación

| Tema | Guía |
| --- | --- |
| Primer proyecto | [Tutorial](docs/GETTING_STARTED.md) |
| Estrategias | [Strategy Router](docs/ROUTING.md) · [Fast Track](docs/FAST_TRACK.md) · [Software Factory](docs/FACTORY.md) |
| Optimización de contexto | [Contexto y métricas](docs/CONTEXT.md) |
| Personalización | [Configuración](docs/CONFIGURATION.md) · [Perfiles propios](docs/CUSTOM_PROFILES.md) |
| Comandos e integración | [Comandos](docs/COMMANDS.md) · [Cursor](docs/CURSOR_INTEGRATION.md) |
| Arquitectura y soporte | [Arquitectura](docs/ARCHITECTURE.md) · [Solución de problemas](docs/TROUBLESHOOTING.md) |
| Migración | [Desde Spec-Kitty](docs/MIGRATION_FROM_SPEC_KITTY.md) |
| Desarrollo del framework | [Cómo contribuir](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) |

## Licencia

[MIT](LICENSE). Incluye material adaptado de otros proyectos; las atribuciones están en
[NOTICE](NOTICE).
