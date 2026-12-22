# Software Factory

Factory no es un motor genérico. Es un preset YAML: una lista ordenada de etapas conocidas que
reutilizan ODD, la feature SDD, los Work Units y la trazabilidad.

`sindri route` solo recomienda. `/sindri.run` y `sindri start` abren el workflow, muestran las
etapas y los controles, y esperan aprobación. No hacen commit, push, merge ni despliegue.

## Presets incluidos

| Preset | Estrategia | Para qué |
|---|---|---|
| `quick` | ODD | Cambios rápidos |
| `structured` | SDD | Desarrollo estructurado |
| `factory` | Factory | Sistemas amplios, con hitos |
| `team` | Factory | Ejemplo de workflow de equipo |

```bash
sindri preset list
sindri preset show factory
sindri start --input evaluacion.json --workflow factory
sindri start --input evaluacion.json --strategy sdd --workflow structured
```

Una elección explícita se rechaza si la política de riesgo no la permite. ODD sigue prohibido en
un cambio sensible. `adaptive.workflow` solo se aplica cuando su estrategia coincide con la
decisión ya aceptada. `--workflow` sí puede elegir otra estrategia permitida.

## Configuración

Los presets incluidos viajan con el paquete. Un equipo puede añadir o reemplazar uno en
`.sindri/workflows/<id>.yaml`. `sindri.yaml` puede fijar el preset por defecto:

```yaml
adaptive:
  workflow: team
```

Cada preset declara:

- `id` y `version`
- `description`
- `strategy`: `odd`, `sdd` o `factory`
- `request_types`
- `stages`, en orden. La última debe ser `deliver`
- `artifacts`
- `gates`
- `approvals`

Etapas conocidas: `intake`, `clarify`, `specify`, `plan`, `milestone`, `tasks`, `assess`,
`approve`, `implement`, `validate`, `review`, `deliver`.

Controles obligatorios: `approval`, `tests`, `code_review`, `security`. Un preset no puede
quitarlos. Tampoco puede declarar `commands`, `run`, `script`, `shell` ni `exec`. Solo se ejecutan
los comandos de `sindri.yaml`, con el runner que ya existía.

## Tutorial: un workflow de equipo

1. Copia el ejemplo incluido:

```bash
mkdir -p .sindri/workflows
sindri preset show team
```

2. Escribe `.sindri/workflows/team.yaml`:

```text
id: team
version: 1
description: Flujo del equipo, con un hito antes de las tareas.
strategy: factory
request_types: [feature, bugfix, chore]
stages: [intake, specify, plan, milestone, tasks, implement, validate, review, deliver]
artifacts: [spec.md, plan.md, milestone.md, tasks.md, work-units.json, review.md, delivery.md]
gates: [approval, tests, code_review, security]
approvals: [work_units]
```

3. Valida el preset y úsalo:

```bash
sindri preset show team
sindri start --input evaluacion.json --workflow team
```

Antes de aprobar, revisa las etapas y los gates. `sindri workflow approve` fija el hash del
preset. Si el YAML o el alcance cambian, hay que aprobar otra vez.

4. Continúa con los comandos que ya existen. `sindri workflow advance` crea `plan.md`,
`milestone.md` o `tasks.md` solo si todavía no existen. Reanudar con `sindri start --resume`
usa el mismo `WF-00N` y la misma feature.

5. La entrega se bloquea si falta una dependencia, si un test falló o si `sindri workflow check`
no pasa. `sindri workflow deliver` exige también `delivery.md`, igual que el flujo SDD.
Una etapa desconocida, un YAML inválido o un intento de ejecución arbitraria se rechazan al cargar
el preset.

## Ejemplos

- [`examples/factory-small`](../examples/factory-small): un proyecto pequeño
- [`examples/factory-monorepo`](../examples/factory-monorepo): dos módulos
- [`examples/factory-modules`](../examples/factory-modules): tres módulos

## Límites

- No hay un grafo de tareas ni plugins. El preset es una lista ordenada.
- No se ejecutan varios agentes en paralelo.
- La CLI no redacta la especificación. Eso sigue siendo trabajo de `/sindri.specify` y del resto
  del flujo SDD.
- Sindri no hace merge ni despliegue.
