"""
Discovery Graph Builder — Transforms raw_index.json into graph.json.

Produces two graph levels:
  file_level   — nodes are source files, edges are import relationships
  module_level — nodes are directory modules, edges are aggregated dependencies

No external dependencies required.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone

# ── Helpers ───────────────────────────────────────────────────────────────────

def assign_module(file_path: str, modules: list[dict]) -> str:
    """Return the module name whose path is a prefix of file_path."""
    # Sort by path length descending → most-specific match first
    for module in sorted(modules, key=lambda m: -len(m["path"])):
        prefix = module["path"]
        if file_path.startswith(prefix + "/") or file_path == prefix:
            return module["name"]
    # Fallback: first directory component
    parts = Path(file_path).parts
    return parts[0] if len(parts) > 1 else "root"


def is_relative_import(import_str: str) -> bool:
    return import_str.startswith(".") or import_str.startswith("/")


def resolve_relative(from_file: str, import_str: str, file_set: set) -> str | None:
    """
    Attempt to resolve a relative import to an actual file in file_set.
    Returns the matching path or None.

    Fase 1 §3.3: el fallback basename-match se eliminó. Resolvía por *stem*
    de archivo (ej: "./utils" → cualquier utils.* en el repo), lo que generaba
    aristas falsas por colisión de nombres (varios __init__.py, helpers, etc.).
    Con §3.2 resolviendo absolutos correctamente, el fallback deja de ser
    necesario. Si un relativo no resuelve exactamente, no genera arista.
    """
    from_dir = str(Path(from_file).parent)
    # Normalize: strip ./ prefix (Fase 0 hallazgo: lstrip("./") trataba los
    # chars como set, no como prefijo → "../foo" se convertía en "foo".
    # Ahora strip iterativo de prefijos ./ y ../.
    stripped = import_str
    up_levels = 0
    while True:
        if stripped.startswith("../"):
            up_levels += 1
            stripped = stripped[3:]
        elif stripped.startswith("./"):
            stripped = stripped[2:]
        else:
            break

    # Compute base dir accounting for ../ (subir N directorios)
    base_dir = Path(from_dir)
    for _ in range(up_levels):
        base_dir = base_dir.parent
    base_dir_str = str(base_dir)

    # Try direct match with common extensions
    for ext in ("", ".ts", ".tsx", ".js", ".jsx", ".py", ".java", ".go", ".cs", ".rb"):
        candidate = stripped + ext
        # Try as absolute path from root
        if candidate in file_set:
            return candidate
        # Try relative from base_dir (resuelve ./ y ../ correctamente)
        joined = str(Path(base_dir_str) / candidate)
        if joined in file_set:
            return joined

    return None


def infer_module_from_import(import_str: str, modules: list[dict]) -> str | None:
    """Try to match a non-relative import string to a module by name."""
    import_lower = import_str.lower().replace("/", ".").replace("\\", ".")
    for module in modules:
        if module["name"].lower() in import_lower:
            return module["name"]
    return None


# ── Absolute import resolution (Fase 1 §3.2) ─────────────────────────────────
#
# Antes: los absolutos se descartaban (is_relative_import solo aceptaba `.`/`/`)
# → 0 aristas en LangChain, 0.03 densidad en Prometheus.
# Ahora: resolvemos absolutos internos a archivos reales del file_set, por
# lenguaje. Los externos (no presentes en el repo) se ignoran (no son aristas
# internas, y ya quedan como external_dependencies).

_GO_MODULE_RE = re.compile(r"^\s*module\s+(\S+)", re.MULTILINE)


def _read_go_module_prefix(project_path: Path) -> str | None:
    """Lee `module <prefix>` de go.mod en la raíz del repo. None si no hay."""
    go_mod = project_path / "go.mod"
    if not go_mod.is_file():
        return None
    try:
        m = _GO_MODULE_RE.search(go_mod.read_text(encoding="utf-8", errors="ignore"))
        return m.group(1) if m else None
    except Exception:
        return None


def resolve_go_absolute(
    import_str: str, file_set: set, go_module_prefix: str | None
) -> str | None:
    """Resuelve un import absoluto de Go a un archivo interno.

    Estrategia: si el import empieza con `<module_prefix>/`, se reescribe a
    ruta local (ej: `github.com/acme/app/internal/db` → `internal/db`) y se
    busca contra file_set probando extensiones `.go` y directorios (paquetes).
    """
    if not go_module_prefix:
        return None
    if not import_str.startswith(go_module_prefix + "/"):
        return None  # externo o stdlib
    local = import_str[len(go_module_prefix) + 1:]
    # Probar como archivo directo (.go) o como paquete (cualquier *.go en el dir)
    if local + ".go" in file_set:
        return local + ".go"
    # Paquete: directorio local — cualquier archivo .go del dir resuelve al dir
    dir_prefix = local + "/"
    pkg_files = [f for f in file_set if f.startswith(dir_prefix) and f.endswith(".go")]
    if pkg_files:
        # Heurística: preferir el que NO sea test.
        # sorted() garantiza determinismo (file_set es un set → orden de iteración
        # varía por proceso por PYTHONHASHSEED). Sin esto, dos corridas sobre el
        # mismo repo producen grafos distintos. Hallazgo de revisión Fase 1.
        non_test = sorted(f for f in pkg_files if not f.endswith("_test.go"))
        return (non_test or sorted(pkg_files))[0]
    return None


def _detect_python_package_roots(file_set: set) -> list[str]:
    """Detecta raíces de paquete Python (directorios con __init__.py).

    Cubre los layouts más comunes:
      - flat:      myapp/__init__.py            → root "."
      - src:       src/myapp/__init__.py        → root "src"
    Namespace packages (PEP 420, sin __init__.py) y editable installs NO se
    cubren — se documenta como limitación conocida (Q3/Q5).
    """
    roots = set()
    for path in file_set:
        if not path.endswith("/__init__.py") and path != "__init__.py":
            continue
        # El root del paquete es el directorio padre del primer __init__.py
        # subiendo hasta que deja de haber __init__.py.
        parts = Path(path).parts
        # parts[-1] == "__init__.py"; subir mientras el padre también tenga __init__
        depth = len(parts) - 1
        while depth > 0:
            parent = "/".join(parts[:depth]) + "/__init__.py"
            if parent in file_set:
                depth -= 1
            else:
                break
        roots.add("/".join(parts[:depth]) if depth > 0 else ".")
    # PEP 420 / src-layout sin __init__.py: sin esto, un proyecto moderno queda
    # con cero aristas y nadie se entera. Los roots implícitos van al final, así
    # que un __init__.py real sigue teniendo prioridad.
    for implicit in (".", "src"):
        if implicit == "." or any(f.startswith(implicit + "/") for f in file_set):
            roots.add(implicit)
    return sorted(roots, key=len, reverse=True)  # más largos primero


def resolve_python_absolute(
    import_str: str, file_set: set, py_roots: list[str]
) -> str | None:
    """Resuelve un import absoluto dotted de Python a un archivo interno.

    `from a.b.c import x` → busca a/b/c.py o a/b/c/__init__.py bajo cada root.
    `import a.b.c` → idem.
    """
    # import_str puede ser "a.b.c" o "a.b.c as x" — tomar la parte limpia
    mod_path = import_str.replace(".", "/").split(" as ")[0].strip()
    if not mod_path or "/" not in mod_path and "." not in import_str:
        # import simple (un solo segmento) — puede ser paquete top-level
        mod_path = import_str.replace(".", "/").split(" as ")[0].strip()
    for root in py_roots:
        base = mod_path if root == "." else f"{root}/{mod_path}"
        # Caso 1: módulo como archivo
        if base + ".py" in file_set:
            return base + ".py"
        # Caso 2: paquete (cualquier archivo bajo base/ que NO sea __init__ preferido)
        dir_prefix = base + "/"
        pkg_files = [
            f for f in file_set
            if f.startswith(dir_prefix) and f.endswith(".py") and not f.endswith("/__init__.py")
        ]
        if pkg_files:
            # sorted() para determinismo (ver nota en resolve_go_absolute).
            return sorted(pkg_files)[0]
        # Caso 3: el __init__.py del paquete
        init = base + "/__init__.py"
        if init in file_set:
            return init
    return None


# ── TypeScript alias resolution (Paso 2) ──────────────────────────────────────
#
# TS/JS usan imports relativos (./, ../) — que resolve_relative ya maneja —
# PERO monorepos y frameworks usan path aliases de tsconfig.json:
#   "@nestjs/common" → "packages/common/src"  (via tsconfig.compilerOptions.paths)
#   "@app/*"         → "src/*"
# Sin resolver estos, NestJS se queda en densidad 1.72 (los aliases no generan
# aristas). Este resolvedor lee tsconfig.json una sola vez y mapea aliases.

# tsconfig.json anidado puede tener "extends"; se sigue recursivamente (limitado).
_TS_PATHS_CACHE: dict[str, list[tuple[str, str]]] = {}  # repo_root → [(pattern, target), ...]


def _strip_jsonc(text: str) -> str:
    """Limpia comentarios // y /* */ y trailing commas de JSONC, respetando strings.

    Tokenizador char-a-char: dentro de un string (incluye escapes con \\) no
    se tocan ni // ni */. Fuera de strings, // → fin de línea, /* */ → bloque.
    Esto evita el bug de romper rutas como "./packages/common/*" (que tienen //).
    """
    out = []
    i = 0
    n = len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        # Fuera de string
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            # Comentario de línea: saltar hasta \n
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            # Comentario de bloque: saltar hasta */
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    result = "".join(out)
    # Trailing commas fuera de strings (seguro ahora: strings ya respetados)
    result = re.sub(r",\s*([}\]])", r"\1", result)
    return result


def _load_tsconfig_paths(repo_root: Path) -> list[tuple[str, str]]:
    """Lee tsconfig.json (y extends) y devuelve lista de (alias_pattern, target).

    alias_pattern: "@nest/*" o "@app" (sin comodín = match exacto).
    target: "packages/nest" o "src/*" (ruta relativa al root del tsconfig).
    """
    cache_key = str(repo_root)
    if cache_key in _TS_PATHS_CACHE:
        return _TS_PATHS_CACHE[cache_key]

    aliases: list[tuple[str, str]] = []

    # Buscar tsconfig.json en la raíz y subdirectorios comunes
    candidates = [
        repo_root / "tsconfig.json",
        repo_root / "tsconfig.base.json",
    ]
    # También tsconfig.json en subdirs (monorepo estilo NestJS: packages/*/tsconfig.json)
    for sub in ("packages", "apps", "libs"):
        subdir = repo_root / sub
        if subdir.is_dir():
            for child in subdir.iterdir():
                tc = child / "tsconfig.json"
                if tc.is_file():
                    candidates.append(tc)

    seen_configs: set[Path] = set()

    def parse_tsconfig(path: Path, depth: int = 0):
        if path in seen_configs or depth > 5:
            return
        seen_configs.add(path)
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return
        # tsconfig.json admite comentarios // y /* */ y trailing commas.
        # Limpiar SIN romper strings que contengan // (como "./pkg/sub").
        # Estrategia: tokenizar respetando strings, y solo eliminar comentarios
        # y trailing-comas fuera de strings.
        cleaned = _strip_jsonc(content)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            # Fallback: intentar solo con trailing commas (sin tocar comentarios)
            try:
                data = json.loads(re.sub(r",\s*([}\]])", r"\1", content))
            except json.JSONDecodeError:
                return
        compiler = data.get("compilerOptions", {})
        paths = compiler.get("paths", {})
        base_url = compiler.get("baseUrl", ".")
        # Resolver baseUrl relativo al dir del tsconfig
        base_dir = (path.parent / base_url).resolve()
        try:
            base_rel = base_dir.relative_to(repo_root)
            base_prefix = str(base_rel).replace("\\", "/")
        except ValueError:
            base_prefix = base_url
        for pattern, targets in paths.items():
            if not isinstance(targets, list) or not targets:
                continue
            target = targets[0]
            # Combinar baseUrl + target y normalizar agresivamente.
            full_target = f"{base_prefix}/{target}".replace("\\", "/")
            # Limpiar TODO ./ inicial y dobles slashes (puede haber varios).
            while True:
                new = full_target
                new = new.replace("//", "/")
                # Quitar cualquier "./" al inicio (puede quedar después de combinar)
                if new.startswith("./"):
                    new = new[2:]
                if new == full_target:
                    break
                full_target = new
            full_target = full_target.strip("/")
            aliases.append((pattern, full_target))
        # Seguir extends
        extends = data.get("extends")
        if isinstance(extends, str):
            extends_path = (path.parent / extends).resolve()
            parse_tsconfig(extends_path, depth + 1)

    for tc in candidates:
        if tc.is_file():
            parse_tsconfig(tc)

    _TS_PATHS_CACHE[cache_key] = aliases
    return aliases


def resolve_ts_absolute(
    import_str: str, file_set: set, ts_paths: list[tuple[str, str]]
) -> str | None:
    """Resuelve un import alias de TS/JS a un archivo interno.

    "@nestjs/common" → mapea via tsconfig paths a "packages/common/src" y luego
    busca ese directorio/archivo en file_set.
    """
    if not ts_paths:
        return None
    # Solo imports que no sean relativos (./ ../) ni bare packages (react, lodash)
    # Los bare packages sin alias no resuelven a archivos internos.
    for pattern, target in ts_paths:
        matched_prefix = None
        if pattern.endswith("/*"):
            # Wildcard: "@app/*" matchea "@app/foo/bar"
            prefix = pattern[:-2]
            if import_str == prefix or import_str.startswith(prefix + "/"):
                matched_prefix = prefix
        else:
            # Match exacto: "@nestjs/common" == "@nestjs/common"
            if import_str == pattern:
                matched_prefix = pattern

        if matched_prefix is None:
            continue

        # Construir la ruta local sustituyendo el alias por el target
        if pattern.endswith("/*"):
            suffix = import_str[len(matched_prefix) + 1:]  # lo que va después de "@app/"
            local = target.replace("/*", "/" + suffix) if "/*" in target else f"{target}/{suffix}"
        else:
            local = target

        local = local.replace("\\", "/").strip("/")

        # Probar como archivo (con extensiones TS/JS) o como directorio/index
        for ext in ("", ".ts", ".tsx", ".js", ".jsx", ".d.ts"):
            candidate = local + ext
            if candidate in file_set:
                return candidate
        # Probar como paquete: <local>/index.*
        for ext in (".ts", ".tsx", ".js", ".jsx"):
            idx = f"{local}/index{ext}"
            if idx in file_set:
                return idx
        # Probar cualquier archivo bajo el directorio (determinista)
        dir_prefix = local + "/"
        pkg_files = sorted(
            f for f in file_set
            if f.startswith(dir_prefix)
            and (f.endswith(".ts") or f.endswith(".tsx"))
            and not f.endswith(".spec.ts") and not f.endswith(".test.ts")
        )
        if pkg_files:
            return pkg_files[0]
    return None


# Variable global para pasar ts_paths al dispatch (inicializada en build_graph).
ts_roots_global: list[list[tuple[str, str]]] = [[]]


# ── Java/Kotlin absolute import resolution (Paso 1) ──────────────────────────
#
# JVM usa imports dotted totalmente cualificados: com.google.common.collect.Lists
# El layout estándar (Maven/Gradle) coloca los sources bajo:
#   src/main/java/com/google/...  o  src/com/google/...  o  com/google/... (raíz)
# Estrategia: detectar los roots de source (dirs que contienen el inicio de la
# estructura de paquete) y mapear com.foo.bar.Baz → <root>/com/foo/bar/Baz.{java,kt}.

def _detect_jvm_source_roots(file_set: set) -> list[str]:
    """Detecta roots de source Java/Kotlin.

    Un root es el directorio que contiene el inicio de la estructura de paquete.
    Estrategia: para cada archivo, encontrar la última ocurrencia de un prefijo
    de paquete conocido (com/, org/, kotlinx/, etc.) y tomar lo anterior como root.

    Usar la ÚLTIMA ocurrencia (no la primera) maneja layouts anidados como
    Kotlin Multiplatform: `.../kotlin/kotlinx/coroutines/Dispatchers.kt` donde
    el root correcto es `.../kotlin/`, no algo anterior.
    """
    roots = set()
    package_prefixes = (
        "com/", "org/", "net/", "io/", "edu/", "gov/", "mil/",
        "android/", "androidx/", "kotlin/", "kotlinx/", "javax/", "jakarta/",
    )
    for path in file_set:
        if not (path.endswith(".java") or path.endswith(".kt")):
            continue
        # Buscar la ÚLTIMA ocurrencia de cualquier prefijo de paquete.
        # `path.rfind` por cada prefijo, tomar el máximo.
        best_idx = -1
        for prefix in package_prefixes:
            idx = path.rfind(prefix)
            if idx > best_idx:
                best_idx = idx
        if best_idx > 0:
            root = path[:best_idx].rstrip("/")
            if root:
                roots.add(root)
    return sorted(roots, key=len, reverse=True)  # más largos primero


def resolve_jvm_absolute(
    import_str: str, file_set: set, jvm_roots: list[str], extensions: tuple[str, ...]
) -> str | None:
    """Resuelve un import absoluto JVM (Java/Kotlin) a un archivo interno.

    `import com.foo.bar.Baz` → busca <root>/com/foo/bar/Baz.{java,kt}.

    import_str puede ser:
      - `com.foo.bar.Baz` (clase concreta)
      - `com.foo.bar.*` (wildcard — resolver al paquete)
      - `com.foo.bar.Baz.InnerType` (tipo anidado — usar la outer class)
    """
    # Limpiar: quitar wildcard y tipos anidados (el último .X puede ser inner)
    clean = import_str.rstrip()
    if clean.endswith(".*"):
        clean = clean[:-2]
    parts = clean.split(".")
    # Probar el path completo y, si no encuentra, ir quitando el último segmento
    # (puede ser inner type o el path está en un nivel superior).
    for n in range(len(parts), 1, -1):
        rel = "/".join(parts[:n])
        for root in jvm_roots:
            base = f"{root}/{rel}" if root != "." else rel
            for ext in extensions:
                if base + ext in file_set:
                    return base + ext
    # Última opción: el import es a un paquete (no clase) — resolver a un
    # archivo del paquete (cualquiera, determinista via sorted).
    pkg_path = "/".join(parts)
    for root in jvm_roots:
        dir_prefix = f"{root}/{pkg_path}/" if root != "." else f"{pkg_path}/"
        pkg_files = [
            f for f in file_set
            if f.startswith(dir_prefix)
            and (f.endswith(".java") or f.endswith(".kt"))
            and not f.endswith("Test.java") and not f.endswith("Test.kt")
            and not f.endswith("Tests.java") and not f.endswith("Tests.kt")
        ]
        if pkg_files:
            return sorted(pkg_files)[0]
    return None


def resolve_absolute_import(
    from_file: str,
    import_str: str,
    file_set: set,
    from_ext: str,
    project_path: Path,
    go_module_prefix: str | None,
    py_roots: list[str],
    jvm_roots: list[str],
) -> str | None:
    """Dispatch por lenguaje para resolver imports absolutos internos."""
    if from_ext == "go":
        return resolve_go_absolute(import_str, file_set, go_module_prefix)
    if from_ext == "py":
        return resolve_python_absolute(import_str, file_set, py_roots)
    if from_ext == "java":
        return resolve_jvm_absolute(import_str, file_set, jvm_roots, (".java",))
    if from_ext == "kt" or from_ext == "kotlin":
        return resolve_jvm_absolute(import_str, file_set, jvm_roots, (".kt", ".java"))
    # TS/JS: aliases diferidos al Paso 2 (resolve_ts_absolute, ver abajo)
    if from_ext in ("ts", "tsx", "js", "jsx", "mjs", "typescript", "javascript"):
        return resolve_ts_absolute(import_str, file_set, ts_roots_global[0])
    return None


# ── Build ─────────────────────────────────────────────────────────────────────

def build_graph(raw_index: dict, project_path: Path | None = None) -> dict:
    file_tree: list[dict] = raw_index.get("file_tree", [])
    imports: list[dict] = raw_index.get("imports", [])
    modules: list[dict] = raw_index.get("modules", [])
    import_agg: dict = raw_index.get("import_aggregation", {})
    meta: dict = raw_index.get("meta", {})

    file_set = {f["path"] for f in file_tree}
    # Mapa path → extensión (para dispatch por lenguaje en resolución de absolutos)
    ext_by_path = {f["path"]: f.get("ext", "") for f in file_tree}

    # Fase 1 §3.2 + Paso 1 + Paso 2: leer metadatos del repo una sola vez
    go_module_prefix = (
        _read_go_module_prefix(project_path) if project_path is not None else None
    )
    py_roots = _detect_python_package_roots(file_set) if project_path is not None else []
    jvm_roots = _detect_jvm_source_roots(file_set)
    # Paso 2: aliases TS (inicializar variable global para el dispatch)
    global ts_roots_global
    if project_path is not None:
        ts_roots_global[0] = _load_tsconfig_paths(project_path)
    else:
        ts_roots_global[0] = []

    # ── File-level nodes ──────────────────────────────────────────────────────
    file_nodes = []
    for f in file_tree:
        file_nodes.append({
            "id": f["path"],
            "name": Path(f["path"]).stem,
            "module": assign_module(f["path"], modules),
            "type": f.get("type", "unknown"),
            "ext": f.get("ext", ""),
            "lines": f.get("lines", 0),
        })

    # ── File-level edges ──────────────────────────────────────────────────────
    file_edges: list[dict] = []
    seen_file_edges: set[tuple] = set()

    for imp in imports:
        from_file = imp["from"]
        import_str = imp["import"]

        if from_file not in file_set:
            continue

        target = None
        if is_relative_import(import_str):
            target = resolve_relative(from_file, import_str, file_set)
        else:
            # Fase 1 §3.2 + Paso 1 + Paso 2: resolver absolutos internos.
            # Antes se descartaban todos → 0 aristas en LangChain, Java, Kotlin.
            from_ext = ext_by_path.get(from_file, "")
            target = resolve_absolute_import(
                from_file, import_str, file_set, from_ext,
                project_path, go_module_prefix, py_roots, jvm_roots,
            )

        if target and target != from_file:
            key = (from_file, target)
            if key not in seen_file_edges:
                seen_file_edges.add(key)
                file_edges.append({
                    "from": from_file,
                    "to": target,
                    "type": "imports",
                })

    # ── Module-level nodes ────────────────────────────────────────────────────
    module_nodes = []
    module_name_set = {m["name"] for m in modules}

    for m in modules:
        # Type breakdown from file_tree
        type_counts: dict[str, int] = defaultdict(int)
        for f in file_tree:
            if assign_module(f["path"], modules) == m["name"]:
                type_counts[f.get("type", "unknown")] += 1

        module_nodes.append({
            "id": m["name"],
            "path": m["path"],
            "file_count": m.get("file_count", 0),
            "dominant_ext": m.get("dominant_ext", ""),
            "type_breakdown": dict(type_counts),
        })

    # ── Module-level edges ────────────────────────────────────────────────────
    # Source 1: aggregated from resolved file-level edges
    mod_edge_weight: dict[tuple, int] = defaultdict(int)

    for edge in file_edges:
        from_mod = assign_module(edge["from"], modules)
        to_mod = assign_module(edge["to"], modules)
        if from_mod != to_mod:
            mod_edge_weight[(from_mod, to_mod)] += 1

    # Source 2: non-relative imports matched to module names via import_agg
    # We know the import package but not the "from" module, so we add
    # semantic edges only when we can match both sides.
    for imp in imports:
        from_file = imp["from"]
        import_str = imp["import"]
        if is_relative_import(import_str):
            continue
        target_mod = infer_module_from_import(import_str, modules)
        if target_mod is None:
            continue
        from_mod = assign_module(from_file, modules)
        if from_mod != target_mod and from_mod in module_name_set and target_mod in module_name_set:
            mod_edge_weight[(from_mod, target_mod)] += 1

    module_edges = [
        {
            "from": from_mod,
            "to": to_mod,
            "weight": weight,
            "type": "depends_on",
        }
        for (from_mod, to_mod), weight
        in sorted(mod_edge_weight.items(), key=lambda x: -x[1])
        if from_mod in module_name_set and to_mod in module_name_set
    ]

    # ── External dependencies ─────────────────────────────────────────────────
    # Top entries from import_agg that don't match any internal module
    external_deps = []
    for pkg, count in list(import_agg.items())[:30]:
        pkg_lower = pkg.lower()
        if not any(m["name"].lower() in pkg_lower for m in modules):
            external_deps.append({"package": pkg, "usage_count": count})
        if len(external_deps) >= 20:
            break

    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "project_path": meta.get("project_path", ""),
            "graph_builder_version": "2.0.0",
            "source": "raw_index.json",
        },
        "file_level": {
            "nodes": file_nodes,
            "edges": file_edges,
            "stats": {
                "nodes": len(file_nodes),
                "edges": len(file_edges),
                # Fase 1 §3.4: densidad y coverage (visibilidad de calidad del grafo).
                # density < 2 → el grafo no permite trazar flujos.
                # coverage < 1% → la mayoría de imports no se resolvieron a aristas.
                "density": len(file_edges) / max(len(file_nodes), 1),
                "coverage": len(file_edges) / max(len(imports), 1),
            },
        },
        "module_level": {
            "nodes": module_nodes,
            "edges": module_edges,
            "stats": {
                "nodes": len(module_nodes),
                "edges": len(module_edges),
            },
        },
        "external_dependencies": external_deps,
    }


# ── Quality warnings ──────────────────────────────────────────────────────────

def unresolved_imports_warning(import_count: int, edge_count: int) -> str | None:
    """Aviso cuando el índice traía imports y el grafo quedó sin aristas.

    Un grafo sin aristas de file-level habiendo imports indexados significa que
    NINGÚN import se resolvió a un archivo interno. Hasta ahora eso era
    silencioso: el builder reportaba `✅ Done` igual y el problema recién se
    notaba río abajo (análisis arquitectónico pobre, `context-engine recommend`
    calculando densidad 0).

    Un proyecto sin imports (``import_count == 0``) es un grafo legítimamente
    vacío y NO dispara el aviso.

    Devuelve el texto del aviso, o ``None`` si no hay nada que avisar.
    """
    if import_count == 0 or edge_count > 0:
        return None
    return (
        f"  ⚠ WARNING: {import_count} imports indexed but 0 file-level edges — "
        f"no internal import could be resolved.\n"
        f"    Downstream: architecture analysis degrades and "
        f"`context-engine recommend` computes density 0.\n"
        f"    Common cause: Python src-layout / namespace packages with no "
        f"__init__.py (absolute imports stay unresolved).\n"
        f"    If this project genuinely has no internal imports, ignore this."
    )
