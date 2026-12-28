# Configuración

Todo está en `sindri.yaml`, en la raíz del proyecto. Lo único obligatorio es la versión:

```yaml
version: 1
```

Después de editarlo, ejecuta `sindri configure`: valida el archivo y actualiza las reglas de Cursor.
Para ver el resultado final, con perfiles y valores por defecto, usa `sindri configure --show`.

## Cómo se combina

1. Valores por defecto.
2. Perfiles, en el orden de la lista. Cada uno se aplica después de los que extiende.
3. Lo que escribes en `sindri.yaml`.

Las listas (`rules`, `standards`, `criteria`, `languages`...) se acumulan. En `paths` y `commands`, tu
valor reemplaza al del perfil, clave por clave.

## Referencia

| Opción | Por defecto | Descripción |
|---|---|---|
| `version` | obligatoria | Versión del formato. Hoy, `1` |
| `project.name` | nombre de la carpeta | Nombre del proyecto |
| `project.description` | vacío | Una frase de contexto para el agente |
| `profiles` | `[]` | Perfiles que se aplican |
| `stack.languages`, `stack.frameworks` | del perfil | Tecnologías |
| `architecture.style` | `unspecified` | Texto libre: `hexagonal`, `layered`, `microservices`... |
| `architecture.rules` | `[]` | Reglas de arquitectura |
| `paths.source`, `paths.tests` | `src`, `tests` | Una ruta o una lista |
| `paths.specs`, `paths.docs` | `specs`, `docs` | Especificaciones y documentación |
| `commands` | del perfil | Comandos por nombre |
| `rules` | del perfil | Reglas de desarrollo |
| `security.standards` | `[OWASP Top 10]` | Estándares de referencia |
| `security.rules` | 4 reglas básicas | Reglas de seguridad |
| `git.base_branch` | `main` | Rama de integración |
| `git.create_branch` | `true` | Crear una rama por feature |
| `git.commit_convention` | `conventional` | Convención de commits |
| `git.pull_request` | `true` | Entregar mediante PR |
| `quality.require_tests` | `true` | Exigir tests, o un motivo escrito, en cada Work Unit |
| `quality.require_code_review` | `true` | Exigir una revisión aprobada |
| `quality.require_acceptance_criteria` | `true` | Exigir escenarios Given/When/Then |
| `quality.max_review_iterations` | `5` | Correcciones antes de pedir ayuda (1 a 20) |
| `quality.max_repair_cycles` | `2` | Ciclos fallidos de una reparación antes de pausar (1 a 20) |
| `quality.criteria` | `[]` | Criterios de calidad propios |
| `adaptive.preference` | `auto` | `factory` hace que `sindri route` la proponga cuando la política lo permite |
| `adaptive.sensitive_paths` | `[]` | Archivos o carpetas que nunca pueden usar ODD |
| `adaptive.workflow` | vacío | Preset por defecto cuando su estrategia coincide con la decisión. Vacío usa `quick`, `structured` o `factory` |
| `context.max_tokens` | `4000` | Tope estimado del paquete de `sindri context --bundle` |
| `context.max_bytes` | `65536` | Tope de bytes del paquete |
| `context.max_files` | `20` | Tope de archivos del paquete, sin contar las reglas |
| `context.snippet_lines` | `40` | Líneas máximas por archivo |
| `metrics.enabled` | `false` | Guardar resúmenes locales. Apagado no escribe nada |
| `modules` | `[]` | Partes de un monorepo |
| `integrations.cursor.enabled` | `true` | Instalar la integración con Cursor |

Las rutas son relativas al proyecto y no pueden contener `..`.

Las reglas son instrucciones para el agente. La CLI hace cumplir `quality`, los formatos y la
trazabilidad, pero no puede comprobar una regla escrita en texto libre.

## Comandos

```yaml
commands:
  test: ./mvnw -B verify
  lint: npm run lint
  integration:
    - docker compose up -d db
    - npm run test:integration
```

- `build`, `lint`, `typecheck` y `test` forman parte de `sindri validate`, en ese orden.
- Los demás se ejecutan por nombre, por ejemplo `sindri run integration`.
- Se ejecutan sin shell: no funcionan `&&`, `|`, `>` ni `$VARIABLE`. Usa una lista para encadenar, o
  un script para algo más complejo.
- No escribas secretos. Los programas heredan las variables de entorno de tu terminal.

> Los comandos se ejecutan con tus permisos. Antes de validar un repositorio que no conoces, revisa
> `sindri.yaml` y `.sindri/profiles/`, igual que harías con un `Makefile`.

## Estrategia adaptativa

Es opcional y solo afecta a [`sindri route`](ROUTING.md):

```yaml
adaptive:
  preference: auto
  sensitive_paths:
    - src/pricing
    - config/production.yaml
```

Puede endurecer la política obligatoria, pero no relajarla.

## Monorepos

```yaml
version: 1
project:
  name: tienda
modules:
  - name: api
    path: apps/api
    profiles: [java-spring]
    architecture:
      style: hexagonal
  - name: web
    path: apps/web
    profiles: [nextjs]
    commands:
      test: npm run test:ci
```

Un módulo admite `name`, `path`, `profiles`, `stack`, `architecture`, `paths`, `commands` y `rules`.
Sus rutas son relativas al módulo, y sus comandos se ejecutan en su carpeta:

```bash
sindri run test --module api
sindri run test
```

El segundo ejecuta los tests de todos los módulos. Las reglas de seguridad, Git y calidad son
comunes.

## Cambiar opciones desde la terminal

```bash
sindri configure --set quality.require_code_review=false
sindri configure --add-profile typescript
```

Si el archivo tiene comentarios que se perderían, el comando se detiene. Edítalo a mano o agrega
`--force`.

## Ejemplos

<details>
<summary>Go</summary>

```yaml
version: 1
profiles: [go]
architecture:
  rules:
    - Los paquetes de dominio no importan paquetes de transporte.
```

</details>

<details>
<summary>.NET con Clean Architecture</summary>

```yaml
version: 1
profiles: [dotnet]
architecture:
  style: clean
  rules:
    - Domain no referencia a Infrastructure.
paths:
  source: src
  tests: tests
```

</details>

<details>
<summary>Prototipo con menos controles</summary>

```yaml
version: 1
profiles: [python]
quality:
  require_tests: false
  require_code_review: false
```

</details>
