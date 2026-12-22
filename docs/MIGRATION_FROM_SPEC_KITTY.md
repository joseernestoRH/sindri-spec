# Migración desde Spec-Kitty

Para proyectos con la herramienta interna de comandos `/spec-kitti.*` y carpeta `.spec-kitti/`. Sindri
no la necesita ni la modifica, y las dos pueden convivir mientras migras.

## Pasos

1. Trabaja en una rama y con los cambios guardados.
2. Instala Sindri y revisa la configuración:

   ```bash
   sindri init
   sindri doctor
   ```

3. Pasa los principios a `.sindri/constitution.md`. Lo que sea stack, comandos o rutas va en
   `sindri.yaml`.

   ```bash
   sindri artifact constitution
   ```

4. Termina las features abiertas con la herramienta anterior. Si prefieres migrar una, sigue la
   sección siguiente.
5. Cuando nadie use la anterior, elimina tú sus comandos, reglas, hooks y carpeta. Sindri no los borra.

Mientras convivan, el agente recibe las reglas de ambas. Conviene que el periodo sea corto.

## Equivalencias

| Antes | Ahora |
|---|---|
| `global-constitution.md` | `.sindri/constitution.md` |
| `local-constitution.md` | `.sindri/constitutions/<módulo>.md` y `modules` en `sindri.yaml` |
| `/spec-kitti.discovery` | `/sindri.discover` |
| `/spec-kitti.tasks` y `/spec-kitti.tasks.shape` | `/sindri.tasks` |
| `/spec-kitti.implement` | `/sindri.implement`, `/sindri.validate` y `/sindri.review` |
| `/spec-kitti.docs` y `/spec-kitti.swagger` | `/sindri.docs` |
| `specify`, `clarify`, `plan`, `amend`, `refactor`, `changelog`, `constitution` | El mismo nombre, con `/sindri.` |
| `task-status.json` y `work-units/<id>.json` | `work-units.json` |
| Scripts de Bash | CLI `sindri` |

Sin equivalente en esta versión:

| Función | Situación |
|---|---|
| Jira y Confluence (`sync`, `sync-status`) | Prevista como extensión futura |
| SonarQube (`sonar`) | Prevista como extensión futura |
| Extracción desde Figma | Prevista como extensión futura |
| Hooks de Git para el changelog | Prevista como extensión futura |
| Telemetría | Eliminada, sin planes de volver |

## Migrar una feature abierta

Las features con nombre `001-nombre` en `specs/` se reconocen sin moverlas:

```bash
sindri feature list
sindri check --stage specify --feature 1
```

`check` indica qué falta. Lo habitual:

1. Los requisitos deben tener el formato `- **FR-001**: ...`.
2. Las tareas deben citar su requisito: `- [ ] T001 [US1] ... (FR-001)`.
3. `work-units.json` cambia de formato. Aparta el anterior y ejecuta `/sindri.tasks`. Para lo que ya
   estaba hecho, aprueba las unidades y márcalas con `sindri wu done`.
4. El historial anterior no se importa. Conserva tu `CHANGELOG.md`; para que Sindri agregue su
   sección, sigue las instrucciones de `sindri changelog compile`.

## Diferencias que conviene conocer

- Los Work Units necesitan aprobación antes de implementarse.
- Un Work Unit es un cambio revisable, con su código y sus tests, y no un solo archivo.
- Las tareas de interfaz ya no se bloquean si falta Figma. Si tu equipo lo exige, escríbelo en `rules`.
- El stack ya no se asume: viene de los perfiles.
