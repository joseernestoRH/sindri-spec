# Changelog

El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto usa
[versionado semántico](https://semver.org/lang/es/).

## [Unreleased]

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
