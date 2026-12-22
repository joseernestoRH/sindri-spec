# Elegir una estrategia

`sindri route` recomienda cómo desarrollar un cambio. Solo recomienda: no ejecuta nada, no escribe
archivos y no usa la red ni un modelo de IA.

| Estrategia | Para qué | Hoy se continúa con |
|---|---|---|
| ODD (*Outcome-Driven Development*) | Cambios pequeños, claros y de bajo riesgo | `/sindri.run` o `sindri start` |
| SDD | Funcionalidades complejas, sensibles o con dudas. Es la opción por defecto | `/sindri.specify` |
| Factory | Sistemas amplios o flujos predefinidos | `/sindri.run` o `sindri start --strategy factory` |

## Uso

```bash
sindri route --input evaluacion.json
sindri route --input evaluacion.json --json
sindri route --input evaluacion.json --strategy sdd
sindri route "Corregir el redondeo del descuento"
```

La ruta de `--input` es relativa al proyecto; `-` lee la entrada estándar. Con una frase sola, los
riesgos quedan como desconocidos y el resultado es SDD con preguntas por aclarar.

## La evaluación

```json
{
  "schema_version": 1,
  "request": "Redondear el descuento hacia abajo",
  "type": "bugfix",
  "complexity": "low",
  "scope": "local",
  "ambiguity": "low",
  "paths": ["src/pricing/discount.py"],
  "modules": [],
  "risks": {
    "authentication": "no",
    "authorization": "no",
    "secrets": "no",
    "payments": "no",
    "critical_data": "no",
    "migrations": "no",
    "public_contract": "no",
    "infrastructure": "no"
  },
  "evidence": [
    {"source": "code", "detail": "apply() usa round() y solo la llama el carrito"}
  ]
}
```

| Campo | Valores |
|---|---|
| `schema_version`, `request` | Obligatorios. La versión es `1` |
| `type` | `bugfix`, `feature`, `refactor`, `docs`, `test`, `dependency`, `chore`, `migration`, `greenfield` |
| `complexity`, `ambiguity` | `low`, `medium`, `high` |
| `scope` | `local`, `module`, `cross_module`, `system` |
| `paths`, `modules` | Archivos afectados, relativos al proyecto, y módulos |
| `risks.*` | `yes`, `no` |
| `evidence[].source` | `code`, `tests`, `docs`, `history`, `user` |

Todos los campos con valores fijos, salvo `source`, admiten también `unknown`. Lo que no se indica es
`unknown`, nunca "sin riesgo".

## Cómo se decide

**1. La política obligatoria** (`core/routing/policy.py`) se aplica primero. ODD queda prohibido si:

- un riesgo es `yes` o `unknown`;
- una ruta o la petición contiene una palabra sensible, como `login` o `migrations`, aunque la
  evaluación diga `no`;
- una ruta está en `adaptive.sensitive_paths`;
- la ambigüedad no es `low`, o la complejidad es `high` o `unknown`;
- el alcance pasa de un módulo o no se conoce;
- no se indican los archivos, o se indica una carpeta;
- no hay evidencia del repositorio (`user` no basta).

Un riesgo desconocido, o una ambigüedad `high` o `unknown`, exige además una aclaración.

**2. El clasificador** (`core/routing/classifier.py`) propone según el tamaño: Factory para sistemas
completos, sistemas nuevos de varios módulos o cambios en tres módulos o más; ODD para cambios locales
y simples en tres archivos como máximo; SDD para el resto.

**3. Tu elección**, con `--strategy`, cambia lo que propone el clasificador, pero no la política. Si la
contradice, el comando mantiene la recomendación y termina con código 1.

Los cambios de tipo `docs` que solo tocan archivos `.md`, `.rst` o `.adoc` no se evalúan por palabras
sensibles: corregir la guía de login no cambia el login.

## El resultado

| Campo | Contenido |
|---|---|
| `schema_version`, `policy_version` | Versiones del formato y de la política |
| `strategy`, `recommended`, `override` | Estrategia final, la recomendada y tu elección |
| `needs_clarification` | Hay preguntas que una persona debe responder |
| `confidence` | `high`, `medium` o `low`. Es orientativa, no una probabilidad |
| `reasons`, `required_controls` | Listas de `code`, estable, y `message` |
| `evidence` | Lo declarado (`stated`) separado de lo que Sindri vio (`observed`) |
| `uncertainty` | Lo que falta o no se pudo confirmar |
| `executed` | Siempre `false` |
| `settings` | Configuración `adaptive` que se aplicó |
| `input_hash` | Huella de la evaluación normalizada |
| `decision_hash` | Huella de la decisión completa |

Con la misma evaluación, configuración y archivos, el JSON es idéntico.

## Límites

- Sindri no comprueba que la evaluación sea cierta. Mira nombres y si existen, no el contenido.
- Las palabras sensibles son una lista en inglés y español. Puede haber falsos positivos, que llevan a
  SDD, y omisiones. Agrega tus carpetas críticas a `adaptive.sensitive_paths`.
- `sindri route` solo recomienda. Para empezar el trabajo, usa [`/sindri.run`](FAST_TRACK.md).
- En un workflow ODD, `sindri check` y `sindri validate` aplican los controles de esa decisión.
