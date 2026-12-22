# Fast Track

`/sindri.run` es el punto de entrada habitual. La CLI equivalente es `sindri start`.
`sindri run test` sigue ejecutando un comando de `sindri.yaml` y no cambia.

El router de [ROUTING.md](ROUTING.md) elige la estrategia. Sindri muestra la decisión y espera.
No implementa nada sin aprobación del alcance.

## ODD

Para un cambio pequeño, claro y de bajo riesgo:

```text
Assess → Approve → Implement → Validate → Review → Deliver
```

El único artefacto es `.sindri/workflows/WF-001/change.json`: objetivo, alcance, criterios de
aceptación, aprobación, estado y evidencia. No se crean `spec.md`, `plan.md`, `tasks.md` ni
Work Units.

```bash
sindri start --input evaluacion.json
sindri workflow scope --accept "El descuento queda redondeado hacia abajo"
sindri workflow approve
sindri workflow authorize
sindri workflow validate
sindri workflow review --status APPROVED
sindri workflow deliver
sindri workflow check
sindri trace
```

`approve` solo debe ejecutarse cuando una persona aceptó el alcance. Si el alcance cambia, la
aprobación deja de valer.

Una entrega exige evidencia real: los comandos se ejecutaron y su código de salida quedó guardado.
Si un test obligatorio falló o no se ejecutó, la entrega se bloquea. Un cambio solo de
documentación puede omitir los tests si se registra el motivo con `--waive-tests`.

## SDD

Si el cambio es complejo, sensible o ambiguo, `sindri start` deja el workflow en SDD, muestra el
preset `structured` y espera aprobación. Después se continúa con `/sindri.specify` y el flujo que
ya existía. No hay una segunda implementación de SDD.

## Factory

Factory usa un preset YAML y la misma feature, los mismos Work Units y las mismas comprobaciones
que SDD. `sindri route` solo la recomienda. Para empezarla:

```bash
sindri preset list
sindri start --input factory.json
sindri workflow approve
sindri workflow advance
```

La configuración de los presets y el tutorial de un workflow de equipo están en
[FACTORY.md](FACTORY.md).

## Escalamiento

Si durante ODD cambia un archivo fuera del alcance, aparece una ruta sensible, un contrato, una
dependencia o un módulo nuevo, o la validación falla dos veces, ODD se pausa. La aprobación se
anula. Los cambios y la evidencia se conservan. No hay rollback automático.

```bash
sindri workflow escalate
```

Eso crea una feature SDD con el objetivo original. Hay que aprobar de nuevo, ahora con Work Units,
antes de seguir implementando.

## Reanudar

```bash
sindri workflow list
sindri start --resume WF-001
sindri workflow show WF-001 --json
```

## Límites

- La CLI no es un aislamiento del editor. Si alguien edita archivos a mano, el siguiente control
  lo detecta y pausa ODD.
- Sindri no hace commit, push ni merge.
