"""Разбивает текст договора на пункты.

usage: python -I segment.py <txt_dir> <selection.csv> <out_dir>
Пишет <out_dir>/<doc_id>.json:
{doc_id, title, contract_type, law, kind, note, source_page, url,
 n_chars, clauses: [{num, section, text}], footnotes: [{num, text}], preamble}
"""
import csv
import json
import os
import re
import sys

NUM = re.compile(r'^\s*(\d{1,2}(?:\.\d{1,3}){0,4})\.?\s+(\S.*)$')
ROMAN = re.compile(r'^\s*([IVXL]{1,6})\.\s+(\S.*)$')
LETTER = re.compile(r'^\s*([а-яё])\)\s+(\S.*)$')
FOOT = re.compile(r'^\s*<(\d{1,3})>\s*(.*)$')


def is_heading(num, rest):
    """Заголовок раздела: '1. ПРЕДМЕТ КОНТРАКТА' или '1. Предмет Контракта' (коротко, без точки в конце)."""
    if '.' in num:
        return False
    letters = [c for c in rest if c.isalpha()]
    upper = letters and sum(c.isupper() for c in letters) / len(letters) > 0.8
    short = len(rest) < 90 and not rest.rstrip().endswith(('.', ';', ':', ','))
    return bool(upper or short)


TITLE = re.compile(r'^\s*((примерн|типов)\w*\s+(государственн\w+\s+)?(\(муниципальн\w+\)\s+)?(контракт|договор|услови)'
                   r'|(государственн\w+\s+)?(контракт|договор)\s*(№|n\b|_)|контракт\s*$|договор\s*$)', re.I)
APPX = re.compile(r'^\s*приложение\s*(№|n)?\s*(\d{1,2})\b', re.I)


def split_cover(lines):
    """Отделяет текст приказа перед самим контрактом (файлы 44-ФЗ Свердловской обл.)."""
    head = '\n'.join(lines[:40]).lower()
    if 'приказыва' not in head:
        return [], lines
    seen_utv = False
    for i, l in enumerate(lines):
        if 'утвержд' in l.lower():
            seen_utv = True
        if seen_utv and i > 5 and TITLE.match(l):
            return lines[:i], lines[i:]
    return [], lines


def segment(text):
    lines = [l.rstrip() for l in text.replace('﻿', '').splitlines() if l.strip()]
    cover, lines = split_cover(lines)
    clauses, footnotes, preamble = [], [], []
    section, cur, cur_parent = None, None, None
    part = 'contract'
    in_footnotes = False
    for line in lines:
        s = line.strip()
        m_a = APPX.match(s)
        if m_a and len(clauses) > 20 and len(s) < 200:
            part = f"appendix_{m_a.group(2)}"
            section, cur, cur_parent = None, None, None
            in_footnotes = False
            continue
        m_f = FOOT.match(s)
        if m_f and (in_footnotes or len(clauses) > 20):
            in_footnotes = True
            footnotes.append({'num': m_f.group(1), 'text': m_f.group(2)})
            cur = footnotes[-1]
            continue
        if in_footnotes:
            cur['text'] += ' ' + s
            continue
        m_r = ROMAN.match(s)
        m_n = NUM.match(s)
        m_l = LETTER.match(s)
        if m_r and len(m_r.group(2)) < 120:
            section = f"{m_r.group(1)}. {m_r.group(2)}"
            cur = None
            continue
        if m_n:
            num, rest = m_n.group(1), m_n.group(2)
            if is_heading(num, rest):
                section = f"{num}. {rest}"
                cur = None
                continue
            cur = {'num': num, 'part': part, 'section': section, 'text': rest}
            cur_parent = num
            clauses.append(cur)
            continue
        if m_l and cur_parent:
            cur = {'num': f"{cur_parent}{m_l.group(1)}", 'part': part, 'section': section, 'text': m_l.group(2)}
            clauses.append(cur)
            continue
        if cur is None and not clauses:
            preamble.append(s)
        elif cur is None:
            # текст сразу после заголовка раздела без номера
            cur = {'num': None, 'part': part, 'section': section, 'text': s}
            clauses.append(cur)
        else:
            cur['text'] += '\n' + s
    # пункты до первого пункта раздела 1 относятся к тексту приказа, а не к договору
    first = next((i for i, c in enumerate(clauses) if c['num'] and c['num'].split('.')[0] == '1'), 0)
    if first:
        cover += preamble + [f"{c['num'] or ''} {c['text']}".strip() for c in clauses[:first]]
        preamble, clauses = [], clauses[first:]
    # уникальный id: часть/номер, повторы (варианты пункта) получают #2, #3
    seen, unnum = {}, {}
    for c in clauses:
        num = c['num']
        if not num:
            # пункт без номера: счётчик внутри раздела, чтобы id совпадали между редакциями
            k = (c['part'], c['section'])
            unnum[k] = unnum.get(k, 0) + 1
            sec = (c['section'] or '').split(' ')[0].rstrip('.') or '0'
            num = f"s{sec}-u{unnum[k]}"
        base = num if c['part'] == 'contract' else f"{c['part']}/{num}"
        seen[base] = seen.get(base, 0) + 1
        c['id'] = base if seen[base] == 1 else f"{base}#{seen[base]}"
    return cover, preamble, clauses, footnotes


def main():
    txt_dir, sel, out_dir = sys.argv[1:4]
    os.makedirs(out_dir, exist_ok=True)
    meta = {r['doc_id']: r for r in csv.DictReader(open(sel, encoding='utf-8'))}
    for f in sorted(os.listdir(txt_dir)):
        doc_id = f[:-4]
        if doc_id not in meta:
            continue
        text = open(os.path.join(txt_dir, f), encoding='utf-8-sig').read()
        cov, pre, cl, fn = segment(text)
        m = meta[doc_id]
        out = {k: m[k] for k in ('doc_id', 'title', 'contract_type', 'law', 'kind', 'note', 'source_page', 'url')}
        out.update(n_chars=len(text), cover='\n'.join(cov), preamble='\n'.join(pre), clauses=cl, footnotes=fn)
        json.dump(out, open(os.path.join(out_dir, doc_id + '.json'), 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        main_cl = [c for c in cl if c['part'] == 'contract']
        variants = sum('#' in c['id'] for c in main_cl)
        apps = sorted({c['part'] for c in cl} - {'contract'})
        print(f"{doc_id:26s} main={len(main_cl):4d} variants={variants:3d} appx={len(apps):2d} "
              f"appx_clauses={len(cl) - len(main_cl):4d} cover_lines={len(cov):3d} foot={len(fn):3d} "
              f"first={main_cl[0]['num'] if main_cl else None}")


if __name__ == '__main__':
    main()
