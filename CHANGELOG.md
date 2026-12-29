# Changelog

El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto usa
[versionado semántico](https://semver.org/lang/es/).

## [Unreleased]

### Added

- `sindri route` recomienda ODD, SDD o Factory con razones, evidencia, incertidumbre y controles, en
  texto o JSON versionado. No ejecuta nada ni usa la red.
- Política de riesgo obligatoria: los cambios sensibles, ambiguos o de riesgo desconocido no pueden
  usar ODD, ni con `--strategy`.
- Sección opcional `adaptive` en `sindri.yaml`: `preference` y `sensitive_paths`.
- `/sindri.run` y `sindri start` abren un workflow: muestran la estrategia y esperan aprobación.
- Fast Track ODD con un solo registro, controles reales y escalamiento a SDD si cambia el alcance.
- `sindri run <comando>` no cambia.
- `sindri context --bundle` arma un contexto acotado y falla si los controles obligatorios no caben.
- Métricas locales opcionales, apagadas por defecto, que distinguen tokens estimados de tokens reales.
- `sindri benchmark` compara el contexto SDD y el adaptativo con estimaciones, no con consumo de Cursor.
- Presets YAML para ODD, SDD y Factory. `sindri start --workflow` y `adaptive.workflow` los eligen
  si la política de riesgo lo permite. Los controles obligatorios no se pueden quitar.
- Factory reutiliza la feature SDD, los Work Units y la trazabilidad. Reanudar no duplica artefactos
  y no hace commit, push, merge ni despliegue.
- `/sindri.implement` acepta `--next`, `--all`, `--resume` y `--parallel`. `sindri wu plan` calcula
  el orden sin modificar archivos. `sindri wu verify` guarda el resultado real de los comandos.
- `--parallel` informa olas compatibles y declara que la ejecución paralela no está disponible.
- Al empezar una Work Unit se registra el árbol sucio previo, para distinguir cambios fuera de alcance.
- `/sindri.fix` repara un defecto del alcance aprobado sin crear otra Work Unit. Una aprobación nueva
  congela requisitos, escenarios y archivos. Tras dos ciclos fallidos, la reparación se pausa.

### Fixed

- `sindri fix verify` renueva la evidencia de una reparación terminada sin reabrirla ni consumir
  ciclos. `sindri fix verify --all` lo hace en lote y ejecuta una sola vez las comprobaciones
  idénticas sobre el mismo árbol.
- `sindri fix defer --wu WU-002 --summary "..."` enlaza un cambio de alcance con la enmienda que lo
  resolvió.
- Integración continua mínima con pytest en GitHub Actions.

- La reparación exige la aprobación del workflow, la rama aprobada, la acción de archivo y el
  criterio de aceptación ya aprobados. El alcance fuera de esos archivos se vuelve a comprobar al
  verificar y al cerrar.
- Una aprobación nueva congela el contrato de alcance, incluidas exclusiones, definición de
  terminado, política y contratos. El estado y la evidencia no cambian esa instantánea.
- La entrega exige evidencia vigente, el comando de prueba actual y un mapa de escenarios con
  revisión de relevancia. Una unidad ya terminada se puede revalidar sin cambiar la aprobación.
- Un hallazgo que reaparece conserva su historial y sus ciclos. Un cambio de alcance sin disponer
  bloquea la entrega. `sindri fix plan` acepta `--all` y un hallazgo todavía no registrado.
- La entrega compara el comando de prueba del módulo de cada Work Unit. Un escenario omitido,
  fallido o sin evidencia vigente bloquea. Una recurrencia tras cerrar la reparación consume un ciclo.
- `adaptive.workflow` ya no sustituye la estrategia decidida. Un preset de Factory configurado no
  impide ODD cuando la política lo permite.
- El escalamiento de ODD a SDD vuelve a continuar en la feature existente, con el preset
  `structured`.
- Un preset personalizado no puede leer un YAML fuera del proyecto a través de un enlace simbólico.

## [0.1.0] - 2026-12-21

Primera versión independiente.

### Added

- CLI `sindri` en Python, probada en macOS. Está diseñada para Linux y Windows, aún sin verificar.
- `sindri.yaml` con valores por defecto, validación y soporte de monorepos.
- 12 perfiles de tecnología y perfiles propios en YAML.
- Integración con Cursor: instalación idempotente, actualización y desinstalación seguras.
- Comandos del flujo completo, desde la constitución hasta la entrega.
- Work Units con aprobación humana y matriz de trazabilidad.
- Discovery de proyectos existentes y changelog generado.

### Security

- Los comandos se ejecutan sin shell, y las rutas no pueden salir del proyecto.
- Sin telemetría.
