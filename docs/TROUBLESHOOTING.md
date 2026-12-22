# Solución de problemas

Empieza siempre por:

```bash
sindri doctor
```

## Instalación

**`sindri: command not found`**. Ejecuta `pipx ensurepath` y abre otra terminal. Si la terminal lo
encuentra y Cursor no, reinicia Cursor para que lea el nuevo PATH.

**`No sindri.yaml found`**. Estás fuera del proyecto, o falta `sindri init`.

**Los comandos no aparecen en Cursor**. Abre la carpeta que contiene `.cursor/`, no una carpeta
superior. Recarga la ventana.

**`Left untouched because you created or edited them`**. No es un error: Sindri respetó esos archivos.
Consulta [cómo recuperarlos](CURSOR_INTEGRATION.md#actualizar).

**`.sindri/manifest.json is corrupt`**. Suele venir de un conflicto de Git. Recupera una versión buena,
o bórralo y ejecuta `sindri update`.

**`leaves the project through a symlink`**. Una carpeta como `.cursor` es un enlace que apunta fuera del
proyecto. Usa una carpeta real.

## Configuración

**`unknown option`**. Hay un nombre mal escrito; el mensaje sugiere el más parecido.

**`uses the shell operator '&&'`**. Escribe los comandos como lista, o usa un script. Consulta
[Comandos](CONFIGURATION.md#comandos).

**No detecta mi tecnología**. Usa `sindri init --profile <nombre>`, o crea un
[perfil](CUSTOM_PROFILES.md).

**Cambié `sindri.yaml` y el agente no se entera**. Falta ejecutar `sindri configure`.

## Flujo

**`There is no active feature`**. Elige una con `sindri feature use 001`, o cambia a su rama.

**Trabaja sobre otra feature**. La rama de Git tiene prioridad sobre `feature use`. Cambia de rama o usa
`--feature`.

**`The Work Units are not approved, or changed after the approval`**. Alguien cambió el alcance.
Revísalo y ejecuta `sindri wu approve`.

**`still has template placeholders`**. Queda texto de la plantilla, como `[FILL IN: ...]`. Complétalo o
borra la sección.

**`FR-002: no task or Work Unit covers it`**. Agrega `(FR-002)` a la tarea que lo implementa, o crea una.

**`was not found` al validar**. El programa no está instalado o no está en el PATH. Si usas otro,
cámbialo en `commands`.

**Los tests pasan a mano y fallan con Sindri**. Los comandos se ejecutan en la raíz del proyecto o del
módulo y sin shell: no se cargan alias ni funciones. Mira el comando exacto con
`sindri validate --dry-run`.

**`discover` muestra pocas dependencias**. El análisis es estático y aproximado. No resuelve imports
dinámicos ni todas las configuraciones de alias.

## Informar de un error

Incluye el resultado de `sindri doctor --json`, el comando y el mensaje completo. Quita antes los
nombres internos y cualquier dato sensible.
