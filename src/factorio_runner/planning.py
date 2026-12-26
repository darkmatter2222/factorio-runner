"""Deterministic arithmetic and layout helpers. Plans are proposals, never evidence."""
from collections import Counter
from html import escape
import math


def production(recipe, rate, product, crafting_speed=1.0):
    if not math.isfinite(rate) or rate <= 0 or not math.isfinite(crafting_speed) or crafting_speed <= 0:
        raise ValueError('Positive finite rate and crafting speed required')
    products = [p for p in recipe['products'] if p['name'] == product]
    if len(products) != 1:
        raise ValueError('Select one product of this recipe')
    p = products[0]
    amount = p.get('amount', (p.get('amount_min', 0) + p.get('amount_max', 0)) / 2)
    amount *= p.get('probability', 1)
    if amount <= 0:
        raise ValueError('Product yield is zero')
    crafts = rate / amount
    return {'crafts_per_second': crafts,
            'machines': math.ceil(crafts * recipe['energy'] / crafting_speed),
            'inputs_per_second': {p['name']: p['amount'] * crafts for p in recipe['ingredients']},
            'note': 'Expected yield, no modules/beacons/productivity; fluid temperature and byproduct disposal must be planned separately.'}


def layout(template, x, y, rotation=0):
    if rotation not in (0, 90, 180, 270) or not all(math.isfinite(v) for v in [x,y]):
        raise ValueError('Finite origin and cardinal rotation required')
    result, occupied = [], set()
    for ent in template['entities']:
        dx, dy = ent['x'], ent['y']
        for _ in range(rotation // 90):
            dx, dy = -dy, dx
        position = {'x': x + dx, 'y': y + dy}
        key = (position['x'], position['y'])
        if key in occupied:
            raise ValueError('Template has duplicate entity centers')
        occupied.add(key)
        result.append({'item': ent['item'], 'position': position,
                       'direction': (ent.get('direction',0) + rotation // 90 * 4) % 16})
    return {'placements': result, 'bill_of_materials': dict(Counter(e['item'] for e in result)),
            'note': 'Unverified proposal: scan footprint, validate each placement live, walk within reach, then build with stable action IDs.'}


def map_svg(scan, observation, center, radius):
    x, y = center['x'] - radius, center['y'] - radius
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {radius*2} {radius*2}">',
             f'<rect x="{x}" y="{y}" width="{radius*2}" height="{radius*2}" fill="#17212b"/>',
             '<style>text{font-family:monospace;font-size:1px;fill:white}</style>']
    for tile in scan.get('water',[]):
        p=tile['position'];parts.append(f'<rect x="{p["x"]}" y="{p["y"]}" width="1" height="1" fill="#266c94"/>')
    for ent in scan['entities']:
        p = ent['position']; name = escape(ent['name'])
        color = {'resource':'#a4b0bd','tree':'#4c965b'}.get(ent['type'], '#e7a851')
        parts.append(f'<circle cx="{p["x"]}" cy="{p["y"]}" r="0.4" fill="{color}"><title>{name}</title></circle>')
    for name,m in observation.get('modules',{}).items():
        a,b,c,d=m['bounds']
        parts.append(f'<rect x="{a}" y="{b}" width="{c-a}" height="{d-b}" fill="none" stroke="#a68cff" stroke-width="0.15"/>')
        parts.append(f'<text x="{a}" y="{b}">{escape(name)}</text>')
    p=observation['character']['position']
    parts.append(f'<circle cx="{p["x"]}" cy="{p["y"]}" r="0.7" fill="#ff527b"/>')
    parts.append('</svg>')
    return '\n'.join(parts)
