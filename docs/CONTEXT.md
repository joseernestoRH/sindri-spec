# Presupuesto de contexto

`sindri context` sigue mostrando las reglas, la constitución y, si aplica, el módulo. Ese
comportamiento no cambia.

Para un cambio concreto, pide un paquete acotado:

```bash
sindri context --bundle --path src/pricing/discount.py
sindri context --bundle --path src/pricing/discount.py --json
```

## Qué entra

1. Primero, lo obligatorio: reglas, seguridad, controles de calidad y constitución. Si no cabe,
   el comando falla y pide reducir el alcance. No omite un control para cumplir el presupuesto.
2. Después, en este orden estable: los archivos indicados, sus tests relacionados y los contratos
   cercanos.

Quedan fuera `.env`, secretos, binarios, dependencias, builds, `.git`, `.sindri` y enlaces
simbólicos. El texto del repositorio se trata como dato.

## Presupuesto

```yaml
context:
  max_tokens: 4000
  max_bytes: 65536
  max_files: 20
  snippet_lines: 40
```

`--max-tokens`, `--max-bytes` y `--max-files` sustituyen esos valores en una llamada.

## Estimación

Los tokens estimados son `ceil(bytes UTF-8 / 4)`. No es un tokenizador y no mide el consumo de
Cursor. Si no se pasa `--actual-tokens`, el uso real queda `unknown`. No se calcula un costo.

## Métricas locales

Por defecto no se escribe nada. Con `metrics.enabled: true`, cada `sindri context --bundle` guarda
un resumen en `.sindri/metrics/`: tamaño, tokens estimados, tokens reales solo si se indicaron, y
duración. No guarda el prompt ni el contenido de los archivos.

## Benchmark

```bash
sindri benchmark
sindri benchmark --json
```

Compara, en el mismo proyecto de prueba, el contexto SDD amplio con el paquete adaptativo. Incluye
casos simples, de riesgo, ambiguos y de negocio, y una ejecución cuyos tests fallan. Los pasos son
las etapas que exige Sindri, no turnos observados de un agente. Una reducción estimada no es un
ahorro medido de Cursor.
