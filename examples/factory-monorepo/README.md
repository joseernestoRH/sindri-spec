# Monorepo

Dos módulos, `api` y `web`. El cambio cruza ambos, así que no puede usar ODD.

```bash
cp -R examples/factory-monorepo /tmp/factory-monorepo
cd /tmp/factory-monorepo
sindri init --modules
sindri start --input assessment.json --workflow factory
```
