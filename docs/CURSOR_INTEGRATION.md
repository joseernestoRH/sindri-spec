# Integración con Cursor

## Qué se instala

| Archivo | Contenido |
|---|---|
| `.cursor/commands/sindri.*.md` | Los comandos del chat, incluido `/sindri.run` |
| `.cursor/rules/sindri-core.mdc` | El flujo de trabajo. Se aplica siempre |
| `.cursor/rules/sindri-project.mdc` | Tu configuración, como instrucciones. Se aplica siempre |
| `.cursor/rules/sindri-module-<nombre>.mdc` | Las reglas de un módulo. Solo se aplica en su carpeta |
| `.sindri/guides/*.md` | Guías de calidad, tests, depuración, refactor y revisión |
| `.sindri/.gitignore` | Excluye el estado local |
| `.sindri/manifest.json` | La lista de lo instalado, con su hash |

Guarda todo en Git. `.sindri/.gitignore` ya excluye lo que no hay que compartir.

## Convivencia con tus reglas

Todo lleva el prefijo `sindri`, así que tus reglas y comandos siguen funcionando. Si ya tienes un
archivo con el mismo nombre, se respeta y aparece en la lista `Left untouched`.

Cursor puede aplicar a la vez tus reglas y las de Sindri. Si se contradicen, corrige una de las dos:
no hay una prioridad garantizada.

El [ejemplo](../examples/existing-cursor-rules) tiene reglas propias, y las pruebas verifican que
queden iguales después de instalar, actualizar y desinstalar.

## Personalizar

- **Reglas del proyecto**: edita `sindri.yaml` y ejecuta `sindri configure`. No edites
  `sindri-project.mdc`, que se genera.
- **Plantillas**: copia una a `.sindri/templates/` con el mismo nombre (`spec.md`, `plan.md`,
  `tasks.md`, `checklist.md`, `review.md`, `delivery.md` o `constitution.md`). Mantén los
  [formatos](COMMANDS.md#artefactos-de-una-feature) que comprueba la CLI.
- **Comandos**: si editas uno, Sindri deja de actualizarlo. Es mejor crear otro con nombre propio.
- **Implementación**: `/sindri.implement` sigue haciendo una unidad. `--all` y `--resume` usan
  `sindri wu plan` y no aprueban el alcance. `--parallel` informa que no hay ejecución aislada.
- **Reparación**: `/sindri.fix` corrige un defecto del alcance aprobado. La CLI comprueba rama,
  digest, archivos y evidencia. La clase del hallazgo la decide el agente o una persona.

## Actualizar

```bash
sindri update --dry-run
sindri update
```

Solo se reemplazan los archivos que siguen como Sindri los dejó. Para recuperar uno que editaste,
bórralo y ejecuta `sindri update`. Con `sindri update --force` se reemplazan todos, con copia previa en
`.sindri/backups/`.

## Desinstalar

```bash
sindri uninstall --dry-run
sindri uninstall
pipx uninstall sindri-spec
```

Se conservan `sindri.yaml`, las especificaciones, la constitución, el historial, los perfiles, las
plantillas propias y lo que hayas editado. Para quitar solo Cursor, pon
`integrations.cursor.enabled: false` y ejecuta `sindri configure`.

## Seguridad

- La integración son archivos de texto. No instala hooks ni procesos.
- El agente ejecuta `sindri` con los permisos de terminal que le des en Cursor.
- `sindri wu approve` depende de que el agente respete la instrucción de esperar tu sí: la CLI no
  puede distinguir quién la ejecuta. Si quieres garantizarlo, no autorices ese comando
  automáticamente en Cursor.
