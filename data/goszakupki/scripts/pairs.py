"""Сравнивает соседние редакции контрактов по пунктам.

usage: python -I pairs.py <processed_dir> <out_dir>
Пишет <out_dir>/pairs.csv (статистика) и <out_dir>/<old>__<new>.json (список изменённых пунктов).
Сопоставление по id пункта в основной части договора; приложения сравниваются так же.
"""
import csv
import difflib
import json
import os
import re
import sys

GROUPS = {
    '44_tek_remont': 4, '44_kap_remont': 2, '44_reklama': 4, '44_pitanie': 2,
    '44_neft': 4, '44_postavka_tovarov': 4, '44_gotovye_blyuda': 4,
}


def norm(t):
    return re.sub(r'\s+', ' ', t).strip()


def load(d, doc_id):
    j = json.load(open(os.path.join(d, doc_id + '.json'), encoding='utf-8'))
    return j, {c['id']: c for c in j['clauses']}


def main():
    src, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    rows = []
    for g, n in GROUPS.items():
        for v in range(1, n):
            old_id, new_id = f"{g}_v{v}", f"{g}_v{v + 1}"
            _, a = load(src, old_id)
            _, b = load(src, new_id)
            changes = []
            for cid in a.keys() | b.keys():
                ta, tb = a.get(cid), b.get(cid)
                if ta and tb:
                    if norm(ta['text']) != norm(tb['text']):
                        ratio = difflib.SequenceMatcher(None, norm(ta['text']), norm(tb['text'])).ratio()
                        changes.append({'id': cid, 'op': 'changed', 'similarity': round(ratio, 3),
                                        'section': tb['section'], 'old': ta['text'], 'new': tb['text']})
                elif ta:
                    changes.append({'id': cid, 'op': 'removed', 'section': ta['section'], 'old': ta['text'], 'new': None})
                else:
                    changes.append({'id': cid, 'op': 'added', 'section': tb['section'], 'old': None, 'new': tb['text']})

            def key(c):
                return [int(x) if x.isdigit() else x for x in re.split(r'[./#]', c['id'])]
            try:
                changes.sort(key=key)
            except TypeError:
                changes.sort(key=lambda c: c['id'])
            json.dump({'old': old_id, 'new': new_id, 'changes': changes},
                      open(os.path.join(out, f"{old_id}__{new_id}.json"), 'w', encoding='utf-8'),
                      ensure_ascii=False, indent=1)
            cnt = {op: sum(c['op'] == op for c in changes) for op in ('changed', 'added', 'removed')}
            small = sum(c['op'] == 'changed' and c['similarity'] >= 0.9 for c in changes)
            rows.append([old_id, new_id, len(a), len(b), cnt['changed'], small, cnt['added'], cnt['removed']])
            print(f"{old_id:24s} -> v{v + 1}: clauses {len(a)}->{len(b)}  changed={cnt['changed']:3d} "
                  f"(минорных {small:3d}) added={cnt['added']:3d} removed={cnt['removed']:3d}")
    with open(os.path.join(out, 'pairs.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['old', 'new', 'clauses_old', 'clauses_new', 'changed', 'changed_similarity_ge_0.9', 'added', 'removed'])
        w.writerows(rows)


if __name__ == '__main__':
    main()
