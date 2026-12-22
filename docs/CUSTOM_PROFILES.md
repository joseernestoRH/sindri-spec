# Perfiles propios

Un perfil describe una tecnología o los acuerdos de un equipo. Es solo datos: no ejecuta código.

## Crear uno

Crea `.sindri/profiles/rust.yaml`:

```yaml
name: rust
description: Rust con Cargo
detect:
  - if_file: Cargo.toml
stack:
  languages: [rust]
paths:
  source: src
  tests: tests
commands:
  build: cargo build
  test: cargo test
  lint: cargo clippy -- -D warnings
rules:
  - No usar unwrap fuera de los tests.
```

Actívalo y revísalo:

```bash
sindri configure --add-profile rust
sindri profile show rust
```

## Opciones

| Opción | Descripción |
|---|---|
| `name` | Opcional. Debe coincidir con el nombre del archivo |
| `description` | Aparece en `sindri profile list` |
| `extends` | Perfil del que parte |
| `detect` | Condiciones para que `init` lo elija. Basta con que se cumpla una |
| `commands` | Comandos, fijos o condicionales |
| `stack`, `architecture`, `paths`, `rules`, `security`, `quality` | Igual que en [`sindri.yaml`](CONFIGURATION.md) |

## Condiciones

- `if_file`: existe el archivo. Admite patrones como `'*.csproj'`.
- `if_contains`: el archivo contiene un texto.

Dentro de una condición deben cumplirse todas las claves. En los comandos se usa la primera opción
que se cumple:

```yaml
commands:
  test:
    - {run: ./mvnw -B test, if_file: mvnw}
    - {run: mvn -B test, if_contains: {pom.xml: junit}}
    - {run: make test}
```

## Extender o reemplazar

Para agregar las normas del equipo a un perfil incluido:

```yaml
name: equipo-pagos
extends: java-spring
architecture:
  style: hexagonal
  rules:
    - Los puertos viven en domain/port.
security:
  standards: [PCI DSS]
```

Si tu perfil se llama igual que uno incluido, lo reemplaza por completo.

## Compartir

Los perfiles se guardan en Git con el proyecto. Para usarlos en varios repositorios, copia el archivo;
instalarlos desde un registro es una idea para el futuro. Si sirve a más gente, propón
[incluirlo](../CONTRIBUTING.md).
