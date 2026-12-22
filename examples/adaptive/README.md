# Fast Track

Proyecto mínimo para recorrer ODD, SDD y el escalamiento de ODD a SDD.
Los comandos de Cursor están en [FAST_TRACK.md](../../docs/FAST_TRACK.md).

```bash
cp -R examples/adaptive /tmp/adaptive
cd /tmp/adaptive
sindri init
```

## ODD

`src/pricing/discount.py` redondea mal. La evaluación está en `odd.json`.

```bash
sindri start --input odd.json
sindri workflow scope --accept "apply_discount redondea hacia abajo a centavos"
sindri workflow approve
sindri workflow authorize
```

Corrige `apply_discount` para que use `quantize` con `ROUND_DOWN`. El test ya espera `89.99`. Después:

```bash
sindri workflow validate
sindri workflow review --status APPROVED
sindri workflow deliver
sindri check
sindri trace
```

No aparecen `spec.md`, `plan.md` ni Work Units.

## SDD

```bash
sindri start --input sdd.json
```

La estrategia es SDD. Continúa con `/sindri.specify`. Factory, con `factory.json`, muestra el preset
y espera aprobación. Los ejemplos de Factory están en `factory-small`, `factory-monorepo` y
`factory-modules`.

## Escalamiento

Empieza el ODD y, después de autorizar, crea también `src/auth/login.py`. El siguiente control pausa
el workflow y anula la aprobación. El archivo nuevo y el arreglo se conservan.

```bash
sindri workflow check
sindri workflow escalate
```
