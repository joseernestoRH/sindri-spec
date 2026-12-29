# Cómo contribuir

## Preparar el entorno

```bash
git clone https://github.com/joseernestoRH/sindri-spec.git sindri-spec
cd sindri-spec
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

En Windows, usa `.venv\Scripts\` en lugar de `.venv/bin/`.

## Reglas del proyecto

1. **El núcleo no conoce lenguajes.** Si hace falta algo para una tecnología, va en un perfil.
2. **El núcleo no conoce agentes.** Lo propio de Cursor va en `integrations/cursor`.
3. **Los archivos del usuario no se pisan.** Todo lo que se instala pasa por `core/installer.py`.
4. **Sin shell.** Solo se ejecutan los comandos definidos en `sindri.yaml` o en un perfil.
5. **Rutas validadas.** Las que vienen de fuera se resuelven con `safe_join`.
6. **Sin dependencias nuevas** salvo que se justifique en el PR.
7. **Idioma**: código, CLI, comandos y plantillas en inglés; documentación en español.

## Cambios habituales

- **Perfil**: agrega `src/sindri/profiles/<nombre>.yaml` y un caso en `test_detection`.
- **Comando del agente**: agrega `src/sindri/prompts/commands/<nombre>.md`. Los tests comprueban que
  los comandos, opciones y guías que menciona existan.
- **Otro agente**: consulta [ARCHITECTURE.md](docs/ARCHITECTURE.md#agregar-otro-agente).

## Pull requests

- Un cambio por PR, con sus tests y su documentación.
- Commits con [Conventional Commits](https://www.conventionalcommits.org).
- Agrega una línea en `CHANGELOG.md`, bajo `[Unreleased]`.
- `.github/workflows/ci.yml` instala las dependencias de desarrollo y ejecuta pytest con Python 3.9
  en cada PR y en cada push a `main`.
- No incluyas secretos, datos reales ni rutas de tu equipo.
