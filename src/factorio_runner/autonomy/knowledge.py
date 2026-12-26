"""On-demand game knowledge and a dependency frontier from live technologies."""
from pathlib import Path

BOOKS = {
    'index': 'docs/GAME_INDEX.md',
    'tool_contracts': 'docs/playbooks/tool-contracts.md',
    'whole_game': 'docs/playbooks/whole-game.md',
    'production': 'docs/playbooks/production.md',
    'research_power': 'docs/playbooks/research-power.md',
    'logistics': 'docs/playbooks/logistics.md',
    'oil': 'docs/playbooks/oil.md',
    'rocket': 'docs/playbooks/rocket.md',
    'recovery': 'docs/playbooks/recovery.md',
}


def read_playbook(root, name):
    if name not in BOOKS:
        raise ValueError('Unknown playbook; choose ' + ', '.join(BOOKS))
    return {'name': name, 'text': (Path(root) / BOOKS[name]).read_text(encoding='utf-8'),
            'authority': 'Guidance only; live recipes, technologies and measurements override it'}


def technology_frontier(technologies, target='rocket-silo'):
    """Topological unfinished dependencies, including trigger research and missing data.

    No guessed science chain or inferred unlock. A disabled prerequisite remains a
    blocker. Researching the target is explicitly not proof of a functioning factory.
    """
    by_name = {t['name']: t for t in technologies if isinstance(t.get('name'), str)}
    ordered, visiting, visited, missing = [], set(), set(), set()
    def visit(name):
        if name in visiting:
            raise ValueError('Cycle in live technology prerequisites: ' + name)
        if name in visited:
            return
        tech = by_name.get(name)
        if tech is None:
            missing.add(name)
            return
        visiting.add(name)
        if not tech.get('researched'):
            for prerequisite in sorted(tech.get('prerequisites', [])):
                visit(prerequisite)
            ordered.append(tech)
        visiting.remove(name)
        visited.add(name)
    visit(target)
    ready, blocked = [], []
    for tech in ordered:
        unmet = [n for n in tech.get('prerequisites', []) if not by_name.get(n, {}).get('researched')]
        row = {k: tech.get(k) for k in ('name', 'research_mode', 'trigger', 'ingredients', 'count', 'energy')}
        row['missing_prerequisites'] = unmet
        if tech.get('enabled') and not unmet:
            ready.append(row)
        else:
            blocked.append({'name': tech['name'], 'enabled': tech.get('enabled', False), 'missing_prerequisites': unmet})
    return {'target': target, 'target_researched': bool(by_name.get(target, {}).get('researched')),
            'ready': ready[:24], 'blocked': blocked[:48], 'missing_definitions': sorted(missing),
            'remaining_count': len(ordered), 'truncated': len(ready)>24 or len(blocked)>48,
            'note': 'Choose a ready dependency, then verify its live material/trigger requirements. Research completion is not production or rocket-launch evidence.'}
