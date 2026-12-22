# Proyecto pequeño

Un solo módulo. El router propone SDD. Factory se elige a mano y respeta la política.

```bash
cp -R examples/factory-small /tmp/factory-small
cd /tmp/factory-small
sindri init
sindri start --input assessment.json --strategy factory --workflow factory
sindri workflow approve
```

El detalle está en [FACTORY.md](../../docs/FACTORY.md).
