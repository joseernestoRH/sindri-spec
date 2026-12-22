# Varios módulos

Tres módulos. El router propone Factory para un cambio que los cubre todos.

```bash
cp -R examples/factory-modules /tmp/factory-modules
cd /tmp/factory-modules
sindri init --modules
sindri route --input assessment.json
sindri start --input assessment.json --workflow factory
```
