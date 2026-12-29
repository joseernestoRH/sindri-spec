# Comandos

## En Cursor

| Comando | Entrada | Resultado |
|---|---|---|
| `/sindri.run` | Requisito | Workflow `WF-001` y la estrategia elegida |
| `/sindri.constitution` | Principios | `.sindri/constitution.md` |
| `/sindri.specify` | Descripción de la feature | `spec.md`, `checklist.md` y la rama |
| `/sindri.clarify` | Tema, opcional | Hasta 5 preguntas; actualiza `spec.md` |
| `/sindri.plan` | Preferencias, opcional | `plan.md` y, si aportan, `research.md`, `data-model.md`, `contracts/`, `quickstart.md` |
| `/sindri.tasks` | Preferencias, opcional | `tasks.md` y `work-units.json` |
| `/sindri.implement` | `WU-001`, `--next`, `--all`, `--resume` o `--parallel` | Código y tests |
| `/sindri.fix` | `F-001`, `--all` o `--resume` | Reparación dentro del alcance aprobado |
| `/sindri.validate` | | `validation.md` |
| `/sindri.review` | | `review.md` |
| `/sindri.deliver` | | `delivery.md` y propuesta de commits |
| `/sindri.amend` | Cambio de alcance | Artefactos actualizados sin rehacer lo terminado |
| `/sindri.refactor` | Cambio pequeño | Código, sin especificación |
| `/sindri.discover` | Carpeta, opcional | `.sindri/discovery/*.md` |
| `/sindri.docs` | Módulo, opcional | Documentación técnica y OpenAPI |
| `/sindri.changelog` | Acción, opcional | Historial y `CHANGELOG.md` |

## En la terminal

`sindri --help` y `sindri <comando> --help` muestran la ayuda. Los comandos funcionan desde cualquier
subcarpeta del proyecto. Las opciones `--json`, `--dry-run` y `--feature` están donde se indica.

### Instalación

| Comando | Qué hace |
|---|---|
| `sindri init [ruta]` | Instala. Opciones: `--name`, `--profile`, `--modules`, `--no-cursor`, `--dry-run`, `--force` |
| `sindri configure` | Valida y aplica `sindri.yaml`. Opciones: `--show`, `--json`, `--set`, `--add-profile`, `--force` |
| `sindri doctor` | Diagnostica. Opción: `--json` |
| `sindri update` | Actualiza los archivos instalados. Opciones: `--dry-run`, `--force` |
| `sindri uninstall` | Quita lo instalado y conserva lo tuyo. Opción: `--dry-run` |
| `sindri profile list` | Lista los perfiles |
| `sindri profile show go` | Muestra un perfil y los que extiende |

`--force` reemplaza archivos que editaste, después de copiarlos en `.sindri/backups/`. En `configure`
solo permite perder los comentarios de `sindri.yaml`.

### Estrategia

| Comando | Qué hace |
|---|---|
| `sindri route "Descripción"` | Recomienda ODD, SDD o Factory sin ejecutar nada. Opciones: `--input` en lugar de la descripción, `--strategy`, `--json` |

El formato de entrada, la política y el JSON están en [ROUTING.md](ROUTING.md).

### Fast Track

| Comando | Qué hace |
|---|---|
| `sindri start "Descripción"` | Crea un workflow y muestra la decisión. Opciones: `--input`, `--strategy`, `--workflow`, `--resume`, `--json` |
| `sindri preset list` | Lista los presets. Opción: `--json` |
| `sindri preset show factory` | Muestra un preset. Opción: `--json` |
| `sindri workflow list` | Lista los workflows. Opción: `--json` |
| `sindri workflow show` | Muestra el activo. Opciones: id, `--json` |
| `sindri workflow resume` | Lo selecciona y dice el siguiente paso |
| `sindri workflow scope` | En ODD: `--objective`, `--accept`, `--path`, `--waive-tests` |
| `sindri workflow approve` | Registra la aprobación del alcance y del preset |
| `sindri workflow advance` | Crea una sola vez la siguiente plantilla que falta |
| `sindri workflow authorize` | Autoriza implementar lo aprobado |
| `sindri workflow validate` | Ejecuta los comandos del proyecto y guarda el resultado. Opción: `--dry-run` |
| `sindri workflow review --status APPROVED` | Guarda la revisión |
| `sindri workflow deliver` | Entrega si hay evidencia de cada control |
| `sindri workflow escalate` | Pasa un ODD pausado a una feature SDD y conserva el trabajo |
| `sindri workflow link --feature 001` | Une un workflow SDD con la feature creada por el flujo existente |
| `sindri workflow check` | Comprueba el workflow. Opciones: `--stage`, `--json` |

`sindri status`, `sindri check`, `sindri trace` y `sindri validate` usan el workflow ODD activo
cuando no se indica `--feature`. El detalle está en [FAST_TRACK.md](FAST_TRACK.md).

### Features

| Comando | Qué hace |
|---|---|
| `sindri feature new "Descripción"` | Crea la feature. Opciones: `--name`, `--no-branch`, `--json` |
| `sindri feature list` | Lista las features. Opción: `--json` |
| `sindri feature use 001-limite` | Elige la feature activa |
| `sindri feature paths` | Muestra sus archivos. Opciones: `--feature`, `--json` |
| `sindri status` | Muestra el avance y el siguiente paso. Opciones: `--feature`, `--json` |
| `sindri artifact plan` | Crea un artefacto si no existe: `plan`, `tasks`, `checklist`, `review`, `delivery` o `constitution`. Opciones: `--feature`, `--module` |

La feature activa se decide en este orden: `--feature`, la variable `SINDRI_FEATURE`, la rama de Git y
la última elegida.

### Work Units

| Comando | Qué hace |
|---|---|
| `sindri wu list` | Lista las unidades y su estado |
| `sindri wu show WU-001` | Muestra una |
| `sindri wu next` | Muestra las que se pueden empezar |
| `sindri wu validate` | Comprueba `work-units.json` |
| `sindri wu approve` | Registra tu aprobación |
| `sindri wu start WU-001` | La marca en curso y guarda los cambios que ya existían |
| `sindri wu done WU-001` | La termina y marca sus tareas |
| `sindri wu block WU-001` | La marca bloqueada |
| `sindri wu reset WU-001` | La devuelve a pendiente |
| `sindri wu plan` | Plan de solo lectura. Modos: `--next`, `--all`, `--resume`, `--parallel` |
| `sindri wu verify WU-001` | Ejecuta los comandos configurados y guarda el código de salida |
| `sindri wu reconcile` | Ajusta `tasks.md` al estado real de las Work Units |

Admiten `--feature`; `list`, `next`, `plan` y `verify`, además, `--json`.

`--all` recorre las unidades en orden de dependencia. `--resume` continúa la unidad en curso y no
reinicia una bloqueada. `--parallel` solo informa olas candidatas: la ejecución paralela no está
disponible en el adaptador de Cursor. Los modos no se combinan.

### Reparación

| Comando | Qué hace |
|---|---|
| `sindri fix record` | Guarda un hallazgo clasificado. Opciones: `--finding`, `--class`, `--wu`, `--requirement`, `--accept`, `--summary`, `--path` |
| `sindri fix plan` | Plan de solo lectura. Opciones: id, `--all`, `--resume`, `--json` |
| `sindri fix start FX-001` | Empieza la reparación y marca review y validación como obsoletos |
| `sindri fix verify FX-001` | Ejecuta los comandos y guarda la evidencia. Si la reparación ya terminó, renueva su evidencia |
| `sindri fix verify --all` | Renueva en una sola ejecución la evidencia obsoleta de reparaciones y Work Units terminadas |
| `sindri fix done FX-001` | Cierra la reparación si la evidencia sigue vigente |
| `sindri fix fail FX-001` | Cuenta un ciclo fallido. Al llegar al tope, pausa |
| `sindri fix defer F-009` | Cierra un hallazgo de alcance o no bloqueante sin repararlo. Opciones: `--wu`, `--summary` |
| `sindri fix status` | Lista las reparaciones |

Un defecto del alcance aprobado no crea otra Work Unit ni pide aprobar de nuevo el mismo alcance.
Un cambio de alcance sigue en `/sindri.amend`. ODD no usa esta reparación.

#### Renovar evidencia de trabajo terminado

Un cambio autorizado posterior sobre el mismo archivo deja obsoleta la evidencia anterior, pero no
reabre un hallazgo resuelto. `sindri fix verify FX-001` vuelve a ejecutar los comandos sobre el
código actual:

- La reparación sigue en `done`, con el mismo id, historial y número de ciclos. Se agrega un evento
  `refreshed` al historial.
- Se exigen la aprobación, la rama, el workflow, el contrato y las acciones de archivo vigentes, y
  un comando `test`. El árbol sucio registrado al empezar la reparación ya no se aplica.
- No edita código ni aprueba la revisión. Espera a que no haya otra reparación en curso.
- Si un comando falla, no arranca o altera los archivos aprobados, la evidencia queda fallida y
  bloquea la entrega, sin consumir ciclos.

`sindri fix verify --all` renueva las reparaciones terminadas y, en aprobaciones con contrato, las
Work Units terminadas cuya evidencia falta, falló, quedó obsoleta o usó otros comandos. Un mismo
comando, módulo y directorio se ejecuta una vez por invocación mientras el árbol no cambie, y cada
evidencia enlaza esa ejecución con `batch` y `execution`. Nada se reutiliza entre invocaciones.

Mientras corriges, ejecuta la regresión puntual de cada arreglo. Renueva la evidencia y ejecuta la
suite completa una vez, con el árbol estable. Registrar de nuevo un hallazgo cerrado sigue contando
como recurrencia y consume un ciclo.

#### Cerrar un cambio de alcance

Cuando la enmienda aprobada está implementada y verificada, ciérralo con
`sindri fix defer F-009 --wu WU-002 --summary "Resuelto por la enmienda"`. El historial guarda la
Work Unit, el motivo y el contrato aprobado. Sin `--wu`, el cierre no deja ese enlace. Ninguna de
las dos formas omite la evidencia exigida para entregar.

#### Actualizar

Reinstala la CLI y ejecuta `sindri update` en cada proyecto, como indica
[Actualizar una instalación](../README.md#actualizar-una-instalación). Las reparaciones, la
evidencia y las aprobaciones existentes se conservan.

### Verificación

| Comando | Qué hace |
|---|---|
| `sindri check --stage tasks` | Comprueba hasta una etapa: `specify`, `plan`, `tasks`, `implement`, `review` o `deliver` (por defecto). Opciones: `--feature`, `--json` |
| `sindri trace` | Muestra la matriz de trazabilidad. Opciones: `--feature`, `--json` |
| `sindri run test` | Ejecuta un comando de `sindri.yaml`. Opciones: `--module`, `--dry-run` |
| `sindri validate` | Ejecuta build, lint, tipos, tests y trazabilidad. Opciones: `--feature`, `--dry-run` |

### Contexto e historial

| Comando | Qué hace |
|---|---|
| `sindri context` | Muestra reglas y constitución para el agente. Opciones: `--module`, `--file` |
| `sindri context --bundle --path src/a.py` | Arma un contexto acotado. Opciones: `--max-tokens`, `--max-bytes`, `--max-files`, `--actual-tokens`, `--json` |
| `sindri benchmark` | Compara estimaciones de contexto SDD y adaptativo. Opción: `--json` |
| `sindri discover [carpeta]` | Indexa el código en `.sindri/discovery/`. Opción: `--json` |
| `sindri changelog add Added "Resumen"` | Registra un cambio. Opción: `--feature` |
| `sindri changelog show` | Muestra el changelog |
| `sindri changelog compile` | Escribe `CHANGELOG.md` |
| `sindri changelog release 1.2.0` | Cierra una versión y lo escribe |

### Códigos de salida

| Código | Significado |
|---|---|
| 0 | Correcto |
| 1 | La comprobación falló o no se pudo completar, o la política rechazó la estrategia elegida |
| 2 | Configuración o evaluación inválida, o comando mal escrito |

## Artefactos de una feature

```text
specs/001-limite-diario/
  spec.md            requisitos FR-001, NFR-001 y criterios SC-001
  checklist.md       calidad de la especificación
  plan.md            decisiones y archivos afectados
  tasks.md           tareas T001, con sus requisitos
  work-units.json    unidades WU-001: tareas, archivos, tests y aprobación
  validation.md      resultado de sindri validate
  review.md          hallazgos y veredicto
  delivery.md        descripción del pull request
```

`check` exige estos formatos:

```text
- **FR-001**: The system MUST ...
**Given** ... **When** ... **Then** ...
- [ ] T001 [P] [US1] Acción con la ruta del archivo (FR-001)
**Status**: APPROVED
```
