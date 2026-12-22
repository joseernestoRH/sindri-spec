# Ejemplos

| Ejemplo | Qué muestra |
|---|---|
| [`go-service`](go-service) | Una feature completa hasta la validación, en `specs/` |
| [`spring-boot-api`](spring-boot-api) | Java 21 con Spring Boot y Maven |
| [`nextjs-app`](nextjs-app) | Next.js con TypeScript |
| [`existing-cursor-rules`](existing-cursor-rules) | Un proyecto con reglas y comandos propios de Cursor |
| [`adaptive`](adaptive) | ODD, SDD y escalamiento con el Fast Track |
| [`factory-small`](factory-small) | Factory en un proyecto pequeño |
| [`factory-monorepo`](factory-monorepo) | Factory en un monorepo de dos módulos |
| [`factory-modules`](factory-modules) | Factory en un proyecto de varios módulos |

Copia uno fuera de este repositorio y pruébalo:

```bash
cp -R go-service /tmp/practica
cd /tmp/practica
sindri init
sindri doctor
sindri validate
```

Necesitas las herramientas de cada tecnología: Go, Maven con JDK 21 o posterior, Node.js 24 o
posterior (antes ejecuta `npm install`), o Python.
