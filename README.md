# Sindri-Spec

**Spec-Driven Agentic Development Framework**
*Forge with purpose. Build with precision.*

Sindri-Spec lleva una idea hasta un cambio revisado y probado con un agente de IA, sin perder por el
camino qué se pidió, qué se decidió y qué se verificó. Funciona con cualquier lenguaje y hoy se
integra con Cursor.

El nombre viene de Sindri, el artesano de la mitología nórdica que forjó Mjölnir.

## El problema

Un agente escribe código rápido, pero si la petición vive solo en el chat:

- los supuestos quedan ocultos y aparecen al final, como errores;
- nadie sabe qué requisito justifica cada archivo;
- "los tests pasan" es una afirmación, no una comprobación;
- cada persona trabaja con instrucciones distintas.

## Qué es Spec-Driven Development

En SDD la especificación se escribe y se acuerda antes que el código, y se versiona junto a él. Cada
etapa deja un documento que alimenta a la siguiente:

```text
Constitution → Specify → Clarify → Plan → Tasks → Implement → Validate → Review → Deliver
```

Sindri-Spec reparte el trabajo en dos partes:

- **Los comandos de Cursor** (`/sindri.*`) guían al agente en lo que necesita criterio.
- **La CLI** (`sindri`) comprueba lo que se puede comprobar: configuración, formato, aprobación,
  trazabilidad y resultado real de los tests.

## Qué ofrece

- **Trazabilidad**: requisito → tarea → Work Unit → archivo → test, con `sindri trace`.
- **Aprobación humana**: no se implementa un Work Unit sin aprobar, y cambiar su alcance la anula.
- **Cualquier stack**: 12 perfiles incluidos; una tecnología nueva es un archivo YAML.
- **Monorepos**: cada módulo tiene sus perfiles, comandos y reglas.
- **Instalación segura**: es idempotente y no toca los archivos que creaste o editaste.
- **Sin telemetría**, sin shell y con una sola dependencia (PyYAML).

## Instalación rápida

Necesitas Python 3.9 o posterior, [pipx](https://pipx.pypa.io) y Cursor. Git es recomendable.

```bash
git clone https://github.com/joseernestoRH/sindri-spec.git sindri-spec
pipx install ./sindri-spec
sindri --version
```

> Sindri-Spec todavía no está publicado en PyPI.

En tu proyecto, nuevo o existente:

```bash
cd mi-proyecto
sindri init
sindri doctor
```

`init` detecta la tecnología, crea `sindri.yaml` e instala la integración. Usa
`sindri init --dry-run` para ver antes los cambios.

## Ejemplo básico

En el chat de Cursor:

```text
/sindri.constitution  El dinero siempre se maneja en centavos enteros
/sindri.specify       Limitar cuánto puede transferir una cuenta por día
/sindri.clarify
/sindri.plan
/sindri.tasks
/sindri.implement
/sindri.validate
/sindri.review
/sindri.deliver
```

En cualquier momento, desde la terminal:

```bash
sindri status
sindri trace
```

El resultado de este ejemplo, hasta la validación, está en
[`examples/go-service`](examples/go-service/specs/001-daily-limit/spec.md). Para hacerlo paso a paso,
sigue el [tutorial](docs/GETTING_STARTED.md).

## Comandos principales

| En Cursor | Para qué |
|---|---|
| `/sindri.run` | Empezar un cambio: ODD, SDD o Factory, con un preset |
| `/sindri.constitution` | Definir los principios del proyecto |
| `/sindri.specify`, `/sindri.clarify` | Escribir la especificación y resolver dudas |
| `/sindri.plan`, `/sindri.tasks` | Diseñar y dividir en Work Units |
| `/sindri.implement` | Implementar lo aprobado |
| `/sindri.validate`, `/sindri.review`, `/sindri.deliver` | Verificar, revisar y preparar el PR |
| `/sindri.amend`, `/sindri.refactor` | Cambiar el alcance, o hacer un cambio pequeño |
| `/sindri.discover`, `/sindri.docs`, `/sindri.changelog` | Documentar código existente y cambios |

| En la terminal | Para qué |
|---|---|
| `sindri init`, `sindri configure`, `sindri doctor` | Instalar, aplicar la configuración y diagnosticar |
| `sindri update`, `sindri uninstall` | Actualizar o quitar la integración |
| `sindri route` | Recomendar una estrategia según el tamaño y el riesgo |
| `sindri start`, `sindri workflow` | Empezar, aprobar, validar y reanudar un workflow |
| `sindri context --bundle`, `sindri benchmark` | Acotar el contexto y comparar estimaciones |
| `sindri status`, `sindri check`, `sindri trace` | Ver el avance y verificar |
| `sindri validate` | Ejecutar build, lint, tipos, tests y trazabilidad |

La referencia completa está en [COMMANDS.md](docs/COMMANDS.md).

## Estructura

```text
src/sindri/
  config/         esquema, perfiles y resolución de sindri.yaml
  core/           features, Work Units, trazabilidad, ejecución, instalador
  commands/       comandos de la CLI
  integrations/   adaptadores de agentes (cursor)
  profiles/       perfiles de tecnología, solo datos
  prompts/        comandos y guías para el agente
  templates/      plantillas de los artefactos
docs/             documentación
examples/         proyectos de ejemplo
tests/            pruebas
```

## Documentación

- [Tutorial](docs/GETTING_STARTED.md)
- [Configuración](docs/CONFIGURATION.md) y [perfiles propios](docs/CUSTOM_PROFILES.md)
- [Comandos](docs/COMMANDS.md) e [integración con Cursor](docs/CURSOR_INTEGRATION.md)
- [Elegir una estrategia](docs/ROUTING.md)
- [Fast Track](docs/FAST_TRACK.md)
- [Software Factory](docs/FACTORY.md)
- [Presupuesto de contexto](docs/CONTEXT.md)
- [Arquitectura](docs/ARCHITECTURE.md)
- [Solución de problemas](docs/TROUBLESHOOTING.md)
- [Migración desde Spec-Kitty](docs/MIGRATION_FROM_SPEC_KITTY.md)
- [Cómo contribuir](CONTRIBUTING.md) y [cambios](CHANGELOG.md)

## Licencia

[MIT](LICENSE). Incluye material adaptado de otros proyectos; las atribuciones están en
[NOTICE](NOTICE).
