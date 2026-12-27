# Tutorial

De cero a un pull request. Los comandos de la CLI, `sindri`, van en la terminal y los
`/sindri.*` en el chat de Cursor.

## 1. Instalar Sindri-Spec

Necesitas Python 3.9 o posterior y [pipx](https://pipx.pypa.io).

```bash
git clone https://github.com/joseernestoRH/sindri-spec.git sindri-spec
pipx install ./sindri-spec
sindri --version
```

Si no encuentra `sindri`, ejecuta `pipx ensurepath` y abre otra terminal.

## 2. Inicializar un proyecto existente

Empieza sin cambios pendientes en Git, para ver bien qué se agrega.

```bash
cd mi-proyecto
sindri init --dry-run
sindri init
```

`init` detecta la tecnología, crea `sindri.yaml` y agrega archivos en `.cursor/` y `.sindri/`. No
modifica los que ya existen. Si no detecta nada, indica el perfil:

```bash
sindri profile list
sindri init --profile python
```

En un monorepo que además tiene un proyecto en la raíz, usa `sindri init --modules`.

¿Quieres practicar sin tocar tu código? Copia un ejemplo:

```bash
cp -R sindri-spec/examples/go-service practica
cd practica
sindri init
```

## 3. Configurar

Abre `sindri.yaml` y revisa los comandos y las reglas:

```yaml
version: 1
project:
  name: mi-proyecto
profiles: [java-spring]
architecture:
  style: hexagonal
  rules:
    - El dominio no depende de Spring.
commands:
  test: ./mvnw -B verify
```

Aplica los cambios y comprueba el resultado:

```bash
sindri configure
sindri configure --show
sindri doctor
```

`doctor` avisa si falta un programa, una carpeta o un comando. Más opciones en
[CONFIGURATION.md](CONFIGURATION.md).

## 4. Comprobar la integración con Cursor

Abre el proyecto en Cursor y escribe `/sindri` en el chat: deben aparecer los comandos. Si no,
recarga la ventana.

Define los principios del proyecto:

```text
/sindri.constitution El dinero siempre se maneja en centavos enteros. Todo cambio lleva tests.
```

En un proyecto grande conviene documentar antes lo que existe con `/sindri.discover`.

Guarda en Git `sindri.yaml`, `.sindri/` y `.cursor/`, para que el equipo use lo mismo.

## 5. Empezar por el Fast Track

Para el día a día:

```text
/sindri.run Corregir el redondeo del descuento
```

El agente evalúa el cambio y Sindri recomienda ODD o SDD. No se escribe código hasta que apruebes
el alcance. El recorrido completo está en [FAST_TRACK.md](FAST_TRACK.md). El flujo SDD de los
pasos siguientes sigue disponible con `/sindri.specify`.

## 6. Crear una especificación

```text
/sindri.specify Limitar cuánto puede transferir una cuenta por día
```

El agente crea la rama y `specs/001-.../spec.md`, con historias, escenarios y requisitos. Léelo:
aquí es barato corregir. Después resuelve las dudas:

```text
/sindri.clarify
```

Comprueba que esté completa:

```bash
sindri check --stage specify
```

## 7. Generar el plan técnico

```text
/sindri.plan
```

Revisa en `plan.md` las decisiones, los archivos afectados y los riesgos. Puedes dar preferencias:
`/sindri.plan Sin dependencias nuevas`.

## 8. Generar y aprobar las tareas

```text
/sindri.tasks
```

El agente crea `tasks.md` y agrupa las tareas en Work Units, con los archivos que puede tocar cada
una. Te las muestra y pide aprobación. Responde con un sí, o apruébalas tú:

```bash
sindri wu list
sindri wu approve
```

Si después cambia el alcance, la aprobación deja de valer y hay que repetirla.

## 9. Implementar

```text
/sindri.implement
```

Implementa el siguiente Work Unit, lo prueba y lo marca como terminado. Repite hasta acabar, o elige
uno: `/sindri.implement WU-002`. `--all` recorre las unidades aprobadas en orden. `--resume`
continúa una ejecución interrumpida. `--parallel` solo muestra candidatas: este adaptador no
ejecuta unidades en paralelo. Para ver el avance:

```bash
sindri status
```

## 10. Ejecutar los tests

```text
/sindri.validate
```

O directamente:

```bash
sindri validate
```

Ejecuta build, lint, tipos y tests, comprueba la trazabilidad y escribe `validation.md`. Termina con
error si algo falla, así que también sirve en CI.

## 11. Revisar el código

```text
/sindri.review
```

El agente revisa el cambio completo y escribe `review.md` con los hallazgos y un veredicto. Ábrelo en
un chat nuevo para que no arrastre el contexto de la implementación. Esta revisión no sustituye a la
de una persona.

Si pide cambios, usa `/sindri.implement`, o `/sindri.amend` si cambia el alcance.

## 12. Preparar el pull request

```text
/sindri.deliver
```

Vuelve a validar, actualiza la documentación, registra el cambio y escribe `delivery.md`, la
descripción del PR. Propone los commits, pero no hace commit ni push sin tu confirmación.

```bash
sindri check
```

Sin `--stage`, comprueba todas las etapas.

## 13. Actualizar y resolver problemas

Para actualizar, trae la versión nueva, reinstala y actualiza cada proyecto:

```bash
git -C sindri-spec pull
pipx install --force ./sindri-spec
cd mi-proyecto
sindri update --dry-run
sindri update
```

Tu configuración y los archivos que editaste se conservan. Si algo falla, empieza por
`sindri doctor` y sigue con [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
