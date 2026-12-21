"""
Discovery Graph Builder — Transforms index.json into graph.json.

Produces two graph levels:
  file_level   — nodes are source files, edges are import relationships
  module_level — nodes are directory modules, edges are aggregated dependencies

No external dependencies required.
"""

from __future__ import annotations

import json
import re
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
    """Resolve a relative import to an exact file of file_set, or None."""
    from_dir = str(Path(from_file).parent)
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


# ── Absolute import resolution ─────────────────────────────────

_GO_MODULE_RE = re.compile(r"^\s*module\s+(\S+)", re.MULTILINE)


def _read_go_module_prefix(project_path: Path) -> str | None:
    """Module path declared in the root go.mod, or None."""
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
    """Map an import under the go.mod module path to a file of that package."""
    if not go_module_prefix:
        return None
    if not import_str.startswith(go_module_prefix + "/"):
        return None
    local = import_str[len(go_module_prefix) + 1:]
    if local + ".go" in file_set:
        return local + ".go"
    dir_prefix = local + "/"
    pkg_files = [f for f in file_set if f.startswith(dir_prefix) and f.endswith(".go")]
    if pkg_files:
        non_test = sorted(f for f in pkg_files if not f.endswith("_test.go"))
        return (non_test or sorted(pkg_files))[0]
    return None


def _detect_python_package_roots(file_set: set) -> list[str]:
    """Directories that Python absolute imports can start from, deepest first."""
    roots = set()
    for path in file_set:
        if not path.endswith("/__init__.py") and path != "__init__.py":
            continue
        parts = Path(path).parts
        depth = len(parts) - 1
        while depth > 0:
            parent = "/".join(parts[:depth]) + "/__init__.py"
            if parent in file_set:
                depth -= 1
            else:
                break
        roots.add("/".join(parts[:depth]) if depth > 0 else ".")
    for implicit in (".", "src"):
        if implicit == "." or any(f.startswith(implicit + "/") for f in file_set):
            roots.add(implicit)
    return sorted(roots, key=len, reverse=True)


def resolve_python_absolute(
    import_str: str, file_set: set, py_roots: list[str]
) -> str | None:
    """Resolve `a.b.c` to a/b/c.py or to the package a/b/c under any root."""
    mod_path = import_str.replace(".", "/").split(" as ")[0].strip()
    if not mod_path or "/" not in mod_path and "." not in import_str:
        mod_path = import_str.replace(".", "/").split(" as ")[0].strip()
    for root in py_roots:
        base = mod_path if root == "." else f"{root}/{mod_path}"
        if base + ".py" in file_set:
            return base + ".py"
        dir_prefix = base + "/"
        pkg_files = [
            f for f in file_set
            if f.startswith(dir_prefix) and f.endswith(".py") and not f.endswith("/__init__.py")
        ]
        if pkg_files:
            return sorted(pkg_files)[0]
        init = base + "/__init__.py"
        if init in file_set:
            return init
    return None


# ── TypeScript alias resolution ───────── ──────────────────────────────────────

_TS_PATHS_CACHE: dict[str, list[tuple[str, str]]] = {}  # repo_root → [(pattern, target), ...]


def _strip_jsonc(text: str) -> str:
    """Remove comments and trailing commas from JSONC without touching strings."""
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
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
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
    result = re.sub(r",\s*([}\]])", r"\1", result)
    return result


def _load_tsconfig_paths(repo_root: Path) -> list[tuple[str, str]]:
    """Read compilerOptions.paths from every tsconfig.json as (alias, target) pairs."""
    cache_key = str(repo_root)
    if cache_key in _TS_PATHS_CACHE:
        return _TS_PATHS_CACHE[cache_key]

    aliases: list[tuple[str, str]] = []

    candidates = [
        repo_root / "tsconfig.json",
        repo_root / "tsconfig.base.json",
    ]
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
        cleaned = _strip_jsonc(content)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            try:
                data = json.loads(re.sub(r",\s*([}\]])", r"\1", content))
            except json.JSONDecodeError:
                return
        compiler = data.get("compilerOptions", {})
        paths = compiler.get("paths", {})
        base_url = compiler.get("baseUrl", ".")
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
            while True:
                new = full_target
                new = new.replace("//", "/")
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
    """Resolve a tsconfig path alias such as @app/x to a file of file_set."""
    if not ts_paths:
        return None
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

        if pattern.endswith("/*"):
            suffix = import_str[len(matched_prefix) + 1:]
            local = target.replace("/*", "/" + suffix) if "/*" in target else f"{target}/{suffix}"
        else:
            local = target

        local = local.replace("\\", "/").strip("/")

        for ext in ("", ".ts", ".tsx", ".js", ".jsx", ".d.ts"):
            candidate = local + ext
            if candidate in file_set:
                return candidate
        for ext in (".ts", ".tsx", ".js", ".jsx"):
            idx = f"{local}/index{ext}"
            if idx in file_set:
                return idx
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


ts_roots_global: list[list[tuple[str, str]]] = [[]]


# ── Java/Kotlin absolute import resolution ───────── ──────────────────────────

def _detect_jvm_source_roots(file_set: set) -> list[str]:
    """Directories where Java or Kotlin package paths begin, deepest first."""
    roots = set()
    package_prefixes = (
        "com/", "org/", "net/", "io/", "edu/", "gov/", "mil/",
        "android/", "androidx/", "kotlin/", "kotlinx/", "javax/", "jakarta/",
    )
    for path in file_set:
        if not (path.endswith(".java") or path.endswith(".kt")):
            continue
        standard = re.match(r"(?:.*/)?src/\w+/(?:java|kotlin)(?=/)", path)
        if standard:
            roots.add(standard[0])
            continue
        best_idx = -1
        for prefix in package_prefixes:
            idx = path.rfind(prefix)
            if idx > best_idx:
                best_idx = idx
        if best_idx > 0:
            root = path[:best_idx].rstrip("/")
            if root:
                roots.add(root)
    return sorted(roots, key=len, reverse=True)


def resolve_jvm_absolute(
    import_str: str, file_set: set, jvm_roots: list[str], extensions: tuple[str, ...]
) -> str | None:
    """Resolve com.foo.Bar, com.foo.* or com.foo.Bar.Inner to a file under any root."""
    clean = import_str.rstrip()
    if clean.endswith(".*"):
        clean = clean[:-2]
    parts = clean.split(".")
    for n in range(len(parts), 1, -1):
        rel = "/".join(parts[:n])
        for root in jvm_roots:
            base = f"{root}/{rel}" if root != "." else rel
            for ext in extensions:
                if base + ext in file_set:
                    return base + ext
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
    """Resolve a non-relative import with the rules of its language."""
    if from_ext == "go":
        return resolve_go_absolute(import_str, file_set, go_module_prefix)
    if from_ext == "py":
        return resolve_python_absolute(import_str, file_set, py_roots)
    if from_ext == "java":
        return resolve_jvm_absolute(import_str, file_set, jvm_roots, (".java",))
    if from_ext == "kt" or from_ext == "kotlin":
        return resolve_jvm_absolute(import_str, file_set, jvm_roots, (".kt", ".java"))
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
    ext_by_path = {f["path"]: f.get("ext", "") for f in file_tree}

    go_module_prefix = (
        _read_go_module_prefix(project_path) if project_path is not None else None
    )
    py_roots = _detect_python_package_roots(file_set) if project_path is not None else []
    jvm_roots = _detect_jvm_source_roots(file_set)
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
            "source": "index.json",
        },
        "file_level": {
            "nodes": file_nodes,
            "edges": file_edges,
            "stats": {
                "nodes": len(file_nodes),
                "edges": len(file_edges),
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
    """Warning text when imports were indexed but none became an edge, or None."""
    if import_count == 0 or edge_count > 0:
        return None
    return (
        f"  ⚠ WARNING: {import_count} imports indexed but 0 file-level edges — "
        f"no internal import could be resolved.\n"
        f"    Common cause: Python src-layout / namespace packages with no "
        f"__init__.py (absolute imports stay unresolved).\n"
        f"    If this project genuinely has no internal imports, ignore this."
    )
