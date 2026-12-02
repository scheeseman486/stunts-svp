#!/usr/bin/env python3
"""Gate operational scripts and the workspace against persistent build/ inputs."""
import ast
from pathlib import Path
import re
from project_paths import (ROOT, PERSISTENT_NAMES, PERSISTENT_FILES,
                           PERSISTENT_COMPONENTS, PERSISTENT_SUFFIXES, assert_disposable_build)

def forbidden(value):
    value = value.replace('\\', '/')
    for match in re.finditer(r'(?<![\w-])build/([\w./-]+)', value):
        parts = Path(match.group(1)).parts
        if parts and (any(p in PERSISTENT_COMPONENTS for p in parts) or Path(parts[-1]).suffix.lower() in PERSISTENT_SUFFIXES):
            return match.group(0)
    for name in (*PERSISTENT_NAMES, *PERSISTENT_FILES):
        if re.search(r'(?<![\w-])build/' + re.escape(name) + r'(?=/|[^\w.-]|$)', value):
            return name
    return None

def constant(node, names):
    if isinstance(node, ast.Constant) and isinstance(node.value, str): return node.value
    if isinstance(node, ast.Name): return names.get(node.id)
    if isinstance(node, ast.BinOp):
        a, b = constant(node.left, names), constant(node.right, names)
        if a is not None and b is not None:
            if isinstance(node.op, ast.Div): return (a.rstrip('/') + '/' + b.lstrip('/')).lstrip('/')
            if isinstance(node.op, ast.Add): return a + b
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'Path' and node.args:
        return constant(node.args[0], names)
    return None

def source_errors(text, filename):
    tree = ast.parse(text, filename=filename)
    errors = set()
    # Direct builder entry points call this checker too, so the privacy audit
    # is enforced even when Make is not used.
    from capture_policy import forbidden_capture_code
    for line, reason in forbidden_capture_code(text):
        errors.add(f'{filename}:{line}: {reason}; see AGENTS.md visual capture gate')
    def scope(body, inherited):
        nodes, children = [], []
        def gather(node):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                children.append(node)
                return
            nodes.append(node)
            for child in ast.iter_child_nodes(node): gather(child)
        for node in body: gather(node)
        names = dict(inherited)
        assignments = {}
        for node in nodes:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name): assignments.setdefault(target.id, []).append(node.value)
        for name in assignments: names.pop(name, None)
        for _ in range(3):
            for name, values in assignments.items():
                resolved = [constant(v, names) for v in values]
                if resolved and resolved[0] is not None and len(set(resolved)) == 1: names[name] = resolved[0]
        for node in nodes:
            value = constant(node, names)
            if value is not None and forbidden(value):
                errors.add(f'{filename}:{node.lineno}: persistent prerequisite path {value!r}')
        for child in children:
            local = dict(names)
            if hasattr(child, 'args'):
                for arg in (*child.args.posonlyargs, *child.args.args, *child.args.kwonlyargs): local.pop(arg.arg, None)
            scope(child.body, local)
    paths = {'ROOT': '', 'BUILD': 'build', 'GENERATED': 'generated', 'ARTIFACTS': 'artifacts', 'CACHE': '.cache'}
    imported = {'ROOT': ''}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == 'project_paths':
            for alias in node.names:
                if alias.name in paths:
                    imported[alias.asname or alias.name] = paths[alias.name]
    scope(tree.body, imported)
    return sorted(errors)

def check(root=ROOT):
    root = Path(root)
    errors = []
    for p in sorted((root / 'tools').glob('*.py')):
        errors.extend(source_errors(p.read_text(), str(p.relative_to(root))))
    texts = [root / 'Makefile']
    texts += [p for folder in ('src', 'tools') for p in (root / folder).rglob('*')
              if p.suffix in ('.h', '.c', '.cpp', '.S', '.sh', '.cmake')]
    for p in texts:
        for line, text in enumerate(p.read_text().splitlines(), 1):
            if forbidden(text): errors.append(f'{p.relative_to(root)}:{line}: {text}')
    storage = assert_disposable_build(root)
    from build_storage import retain_statistics
    statistics = retain_statistics(root, check=True)
    if errors: raise RuntimeError('Build layout gate failed:\n' + '\n'.join(errors))
    return dict(passed=True, python_scripts=len(list((root / 'tools').glob('*.py'))),
                build_storage=storage, statistics=statistics)

if __name__ == '__main__':
    print(check())
